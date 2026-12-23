"""TEscope main window: ties panels, worker threads and results together.

All science goes through :func:`tescope.core.analysis.run_analysis` — the
window only collects an :class:`AnalysisConfig` from the panels and
displays the returned result.
"""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from tescope import __version__

from ..config.io import load_config, save_config
from ..config.model import AnalysisConfig, AnnotationConfig, RepeatSelection
from ..core.analysis import AnalysisResult
from ..core.annotation.schema import add_derived_columns, drop_inconsistent_hits
from ..core.filtering.filters import apply_filters
from ..core.reference.store import ReferenceError, ReferenceStore
from .theme import DEFAULT_THEME, THEMES, app_icon, apply_theme, repolish
from .widgets.elided import ElidedLabel as _ElidedLabel
from .widgets.panels import TeSelectionPanel, TrackPanel
from .widgets.results import ResultsView
from .worker import (
    AnalysisWorker,
    AnnotationLookupWorker,
    FetchWorker,
    SequenceLookupWorker,
    start_in_thread,
)


class SidebarScrollArea(QScrollArea):
    """Vertical-only scroll area whose minimum width is what its content
    needs plus the vertical scrollbar (X02).

    With horizontal scrolling off, a viewport narrower than the content's
    minimum width clips the right edge (rc3 on Windows, 1392 px window:
    the last digit of "Copies 60" and the end of "installed" were cut).
    The previous fixed 400 px minimum ignored the scrollbar and the
    platform's font metrics. Here the minimum is recomputed from the live
    layout (fonts, DPI, long labels), and the scrollbar width is always
    reserved so the content never sits under it.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

    def setWidget(self, widget) -> None:  # noqa: N802 - Qt override
        super().setWidget(widget)
        widget.installEventFilter(self)
        self.updateGeometry()

    def eventFilter(self, obj, event):  # noqa: N802 - Qt override
        if obj is self.widget() and event.type() == QEvent.LayoutRequest:
            self.updateGeometry()  # content minimum may have changed
        return super().eventFilter(obj, event)

    def _needed_width(self) -> int:
        w = self.widget()
        content = 0 if w is None else w.minimumSizeHint().width()
        bar = self.style().pixelMetric(QStyle.PM_ScrollBarExtent, None, self)
        bar = max(bar, self.verticalScrollBar().sizeHint().width())
        return content + bar + 2 * self.frameWidth()

    def minimumSizeHint(self):  # noqa: N802 - Qt override
        hint = super().minimumSizeHint()
        return QSize(max(hint.width(), self._needed_width()), hint.height())

    def sizeHint(self):  # noqa: N802 - Qt override
        hint = super().sizeHint()
        return QSize(max(hint.width(), self._needed_width()), hint.height())


def analysis_inputs(cfg: AnalysisConfig) -> dict:
    """The part of a configuration that determines the analysed numbers.

    Used to tell whether the shown result still matches the left panel
    (X01). Presentation settings (plot, style, output formats, the
    sequence-track and feature-lane visibility) and the locus selection
    are excluded: changing them never makes the shown result outdated.
    """
    d = copy.deepcopy(cfg.to_dict())
    keep = {k: d.get(k) for k in ("assembly", "repeat", "tracks", "filters",
                                  "annotations", "sequence", "chrom_alias")}
    keep["annotations"] = {k: v for k, v in (keep["annotations"] or {}).items()
                           if k != "show_in_plots"}
    keep["sequence"] = {k: v for k, v in (keep["sequence"] or {}).items()
                        if k != "show_track"}
    return keep


class MainWindow(QMainWindow):
    def __init__(self, store: ReferenceStore | None = None,
                 theme_pref: str = DEFAULT_THEME):
        super().__init__()
        self.setWindowTitle(f"TEscope {__version__}")
        # preferred size; limited to the available screen when first shown
        # (RC5-02 / RC5-LINUX-UI-01: a fixed 1280x820 exceeded a
        # 150 %-scaled 1920x1080 screen)
        self.resize(1280, 820)
        self._screen_tracker = None
        self.setAcceptDrops(True)
        self.store = store or ReferenceStore()
        self._threads: list = []  # keep worker/thread refs alive
        self._fetch_message = ""
        self._repeat_annotation = None  # derived frame for the selected repeat
        self._theme_pref = theme_pref if theme_pref in THEMES else DEFAULT_THEME
        # Result ownership (X01). The epoch advances whenever the shown
        # result stops describing the selected inputs (project opened,
        # reference or TE changed, run failed); a run that completes under
        # an older epoch is discarded instead of being shown.
        self._inputs_epoch = 0
        self._run_epoch: int | None = None
        self._run_inputs: dict | None = None
        self._pending_identity: tuple[str, str] | None = None
        self._shown_result = None
        self._shown_inputs: dict | None = None

        central = QWidget()
        central_lay = QVBoxLayout(central)
        central_lay.setContentsMargins(0, 0, 0, 0)
        central_lay.setSpacing(0)
        central_lay.addWidget(self._build_header())
        splitter = QSplitter(Qt.Horizontal)
        self.splitter = splitter
        # neither pane collapses to nothing: Run and the export controls
        # stay reachable at any splitter position (RC5-02 matrix)
        splitter.setChildrenCollapsible(False)
        central_lay.addWidget(splitter, 1)
        self.setCentralWidget(central)

        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(10, 10, 6, 10)
        left_lay.setSpacing(10)
        self.selection = TeSelectionPanel()
        left_lay.addWidget(self.selection, 1)
        self.tracks = TrackPanel()
        left_lay.addWidget(self.tracks, 1)
        # Scrollable sidebar: on short windows / high display scaling the
        # dense control column scrolls instead of compressing controls into
        # each other. The primary Run action stays pinned below the scroll
        # area so it is always visible. (Visual robustness only — same
        # widgets, same behavior.)
        left_scroll = SidebarScrollArea()
        left_scroll.setObjectName("leftScroll")
        left_scroll.setFrameShape(QScrollArea.NoFrame)
        left_scroll.setWidget(left)
        self.left_scroll = left_scroll

        self.run_btn = QPushButton("Run analysis")
        self.run_btn.setObjectName("primaryButton")
        self.run_btn.setMinimumHeight(36)
        self.run_btn.clicked.connect(self.run_analysis)

        left_col = QWidget()
        left_col_lay = QVBoxLayout(left_col)
        left_col_lay.setContentsMargins(0, 0, 0, 10)
        left_col_lay.setSpacing(8)
        left_col_lay.addWidget(left_scroll, 1)
        run_row = QWidget()
        run_lay = QVBoxLayout(run_row)
        run_lay.setContentsMargins(10, 0, 6, 0)
        run_lay.addWidget(self.run_btn)
        left_col_lay.addWidget(run_row)
        splitter.addWidget(left_col)

        self.results = ResultsView()
        self.results.export_guard = self._confirm_export_of_shown_result
        splitter.addWidget(self.results)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([420, 860])

        # menus
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction("Open project…", self.open_project)
        file_menu.addAction("Save project…", self.save_project)
        file_menu.addSeparator()
        file_menu.addAction("Quit", self.close)
        self._build_view_menu()
        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction("About TEscope", self._about)

        # status bar
        self.status_label = _ElidedLabel("Ready")
        self.status_label.setObjectName("statusMessage")
        self.statusBar().addWidget(self.status_label, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress)

        # wiring
        self.selection.genome.assembly_changed.connect(self._on_assembly_changed)
        self.selection.genome.fetch_requested.connect(self._fetch_assembly)
        self.selection.genome.import_requested.connect(self._import_custom)
        self.selection.te.repeat_selected.connect(self._on_repeat_selected)
        self.selection.filters.filters_changed.connect(self._update_filter_counts)
        self.selection.annotation.fetch_requested.connect(self._on_annotation_fetch)
        self.selection.sequence.check_requested.connect(self._on_sequence_check)
        self.selection.sequence.settings_changed.connect(
            self._update_sequence_status)
        self._current_cons_length = 0
        self._plot_style = None  # persists Style-dialog edits across runs
        # project settings that have no GUI control (aggregation, output,
        # chromosome-alias policy, export dpi): kept from the opened
        # project so GUI runs reproduce the file exactly
        self._project_base: AnalysisConfig | None = None

        self._refresh_assemblies()

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        if self._screen_tracker is None:  # first show: fit the screen
            from .screen_fit import (
                ScreenTracker,
                center_on_available,
                fitted_size,
            )

            if not (self.isMaximized() or self.isFullScreen()):
                size = fitted_size(self, self.size())
                self.resize(size)
                center_on_available(self, size)
            self._screen_tracker = ScreenTracker(self)
            # again once the window manager has added the real frame
            self._screen_tracker.place_later(150)

    # -- chrome (visual only) ----------------------------------------------

    def _build_header(self) -> QWidget:
        from PySide6.QtWidgets import QHBoxLayout

        bar = QWidget()
        bar.setObjectName("headerBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 7, 14, 7)
        lay.setSpacing(10)
        icon_label = QLabel()
        icon_label.setPixmap(app_icon().pixmap(26, 26))
        lay.addWidget(icon_label)
        title = QLabel("TEscope")
        title.setObjectName("headerTitle")
        lay.addWidget(title)
        subtitle = QLabel("Transposable Element Consensus Profiling")
        subtitle.setObjectName("headerSubtitle")
        lay.addWidget(subtitle)
        lay.addStretch(1)
        version = QLabel(f"v{__version__}")
        version.setObjectName("headerSubtitle")
        lay.addWidget(version)
        return bar

    def _build_view_menu(self) -> None:
        from PySide6.QtGui import QActionGroup

        view_menu = self.menuBar().addMenu("&View")
        theme_menu = view_menu.addMenu("Theme")
        group = QActionGroup(self)
        group.setExclusive(True)
        for name in THEMES:
            act = theme_menu.addAction(name.capitalize())
            act.setCheckable(True)
            act.setChecked(name == self._theme_pref)
            act.triggered.connect(lambda _=False, n=name: self._set_theme(n))
            group.addAction(act)

    def _set_theme(self, name: str) -> None:
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication

        self._theme_pref = name
        app = QApplication.instance()
        resolved = apply_theme(app, name)
        app.setWindowIcon(app_icon(dark=resolved == "dark"))
        QSettings("TEscope", "TEscope").setValue("theme", name)

    def _set_status_state(self, state: str) -> None:
        """Tint the status message ('' | running | ok | warn | error). GUI thread only."""
        self.status_label.setProperty("state", state)
        repolish(self.status_label)

    # -- drag & drop -------------------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        errors = self.tracks.add_files(paths)
        for e in errors:
            QMessageBox.warning(self, "Unsupported file", e)

    # -- assemblies --------------------------------------------------------

    def _refresh_assemblies(self):
        known = list(self.store.known_assemblies())
        installed = self.store.installed_assemblies()
        self.selection.genome.set_assemblies(known, installed)

    # -- result ownership (X01) -------------------------------------------

    def _invalidate_result(self, message: str | None = None) -> None:
        """The shown result (and any running analysis) no longer describes
        the selected inputs: clear it and make a pending run obsolete."""
        self._inputs_epoch += 1
        self._shown_result = None
        self._shown_inputs = None
        if message is None:
            self.results.clear_result()
        else:
            self.results.clear_result(message)

    def _identity_changed(self, *, assembly: str | None = None,
                          repeat: str | None = None) -> None:
        """Clear when the analysed identity (reference assembly or TE) is
        replaced. Re-selecting the same identity keeps the result."""
        shown = self.results.result
        idents = [self._pending_identity]
        if shown is not None:
            idents.append((shown.config.assembly, shown.config.repeat.name))
        for ident in idents:
            if ident is None:
                continue
            if ((assembly is not None and assembly != ident[0])
                    or (repeat is not None and repeat != ident[1])):
                self._invalidate_result()
                return

    def _confirm_export_of_shown_result(self) -> bool:
        """Export guard: True when the shown result matches the left panel;
        otherwise ask, naming the analysis whose files would be written.
        The exported provenance is always the shown result's own
        configuration, never the current panel settings."""
        r = self.results.result
        if r is None:
            return False
        if r is not self._shown_result or self._shown_inputs is None:
            return True  # not produced by this window's Run (tests/tools)
        try:
            current = analysis_inputs(self.collect_config())
        except Exception:  # noqa: BLE001 - incomplete panel = differs
            current = None
        if current == self._shown_inputs:
            return True
        answer = QMessageBox.question(
            self, "Export the shown result?",
            "The settings in the left panel have changed since the shown "
            "result was computed.\n\n"
            f"The export will contain the shown result — "
            f"{r.repeat_name} on {r.config.assembly}, "
            f"{r.n_selected:,}/{r.n_annotated:,} copies — together with the "
            "settings that produced it (analysis.yaml / .figure.json), not "
            "the current settings. Run analysis first to export results for "
            "the current settings.\n\nExport the shown result anyway?",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        return answer == QMessageBox.Yes

    def _on_assembly_changed(self, assembly: str):
        self._identity_changed(assembly=assembly)
        self._repeat_annotation = None
        self.selection.filters.show_counts(None)
        if not self.store.is_installed(assembly):
            # nothing of another assembly may remain selectable (D01)
            self.selection.te.set_hierarchy(None)
            self.status_label.setText(self._missing_reference_text(assembly))
            return
        try:
            hierarchy = self.store.hierarchy(assembly)
        except ReferenceError as e:
            QMessageBox.critical(self, "Annotation error", str(e))
            return
        self.selection.te.set_hierarchy(hierarchy)
        self.status_label.setText(
            f"{assembly}: {int(hierarchy['n_copies'].sum()):,} annotations, "
            f"{len(hierarchy):,} repeat names"
        )

    def _missing_reference_text(self, assembly: str) -> str:
        """What to do when ``assembly`` is not installed on this computer."""
        if self.selection.genome.is_known(assembly):
            return (f"Reference annotation for {assembly} is not downloaded "
                    "yet — use Download annotation")
        return (f"Reference annotation '{assembly}' is not installed on this "
                "computer — use Import custom… with that RepeatMasker file "
                f"and the name '{assembly}'")

    def _fetch_assembly(self, assembly: str):
        worker = FetchWorker(self.store, assembly)
        self._run_fetch(worker, f"Downloading {assembly} annotation…")

    def _import_custom(self):
        rm_path, _ = QFileDialog.getOpenFileName(
            self, "RepeatMasker annotation",
            "", "RepeatMasker output (*.out *.out.gz *.txt *.txt.gz);;All files (*)",
        )
        if not rm_path:
            return
        # a project that asked for a missing custom assembly suggests its
        # name, so the import satisfies that project
        current = self.selection.genome.current()
        suggested = (current if current and not self.store.is_installed(current)
                     and not self.selection.genome.is_known(current) else "")
        name, ok = QInputDialog.getText(
            self, "Assembly name", "Name for this custom assembly:",
            text=suggested,
        )
        if not ok or not name.strip():
            return
        worker = FetchWorker(self.store, name.strip(), custom_path=rm_path)
        self._run_fetch(worker, f"Importing {Path(rm_path).name}…")

    def _run_fetch(self, worker: FetchWorker, message: str):
        thread = start_in_thread(worker, self)
        self._threads.append((thread, worker))
        self._fetch_message = message
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status_label.setText(message)

        # Workers emit from their own thread. Slots must be bound methods of
        # this QObject with explicit QueuedConnection so they execute on the
        # GUI thread — connecting local closures makes PySide call them
        # directly in the worker thread and crashes Qt (observed segfault).
        worker.progress.connect(self._on_fetch_progress, Qt.QueuedConnection)
        worker.finished.connect(self._on_fetch_done, Qt.QueuedConnection)
        worker.failed.connect(self._on_fetch_failed, Qt.QueuedConnection)
        thread.start()

    def _on_fetch_progress(self, stage: str, done: int, total: int):
        self._set_status_state("running")
        if stage == "download" and total:
            self.progress.setRange(0, 100)
            self.progress.setValue(100 * done // total)
        else:
            self.progress.setRange(0, 0)
            self.status_label.setText(f"{self._fetch_message} ({stage})")

    def _on_fetch_done(self, assembly: str):
        self.progress.setVisible(False)
        self._set_status_state("ok")
        self.status_label.setText(f"Installed {assembly}")
        self._refresh_assemblies()
        self.selection.genome.set_current(assembly)
        # recovery: the open project asked for exactly this reference —
        # restore its repeat now instead of asking for a reopen
        base = self._project_base
        if (base is not None and base.assembly == assembly
                and base.repeat.name
                and not self.selection.te.current_repeat()):
            if self.selection.te.select_repeat(base.repeat.name):
                self.status_label.setText(
                    f"Installed {assembly}; restored repeat {base.repeat.name} "
                    "of the open project")

    def _on_fetch_failed(self, msg: str):
        self.progress.setVisible(False)
        self._set_status_state("error")
        self.status_label.setText("Reference installation failed")
        QMessageBox.critical(self, "Reference installation failed", msg)

    # -- TE / filters ------------------------------------------------------

    def _on_repeat_selected(self, repeat_name: str):
        self._identity_changed(repeat=repeat_name)
        assembly = self.selection.genome.current()
        try:
            sub = self.store.select_repeat(assembly, repeat_name)
        except ReferenceError as e:
            QMessageBox.critical(self, "Selection error", str(e))
            return
        cons_lengths = self.store.consensus_lengths(assembly)
        # same exclusion the analysis applies, so live counts match results
        model_len = int(cons_lengths.get(repeat_name, 0) or 0)
        if model_len > 0:
            sub, _ = drop_inconsistent_hits(sub, model_len)
        self._repeat_annotation = add_derived_columns(sub, cons_lengths)
        self._current_cons_length = model_len
        self._update_filter_counts()
        self._update_annotation_status()
        self._update_sequence_status()

    def _update_filter_counts(self):
        if self._repeat_annotation is None:
            return
        cfg = self.selection.filters.filter_config()
        _, report = apply_filters(self._repeat_annotation, cfg)
        self.selection.filters.show_counts(report.to_rows())

    # -- consensus-feature annotation --------------------------------------

    def _update_annotation_status(self) -> None:
        """Cache-only availability check (fast, no network)."""
        from ..core.features.cache import load_cached
        from ..core.features.model import Compatibility, FeatureProvenance

        panel = self.selection.annotation
        name = self.selection.te.current_repeat()
        if not name or self._current_cons_length <= 0:
            panel.set_status("No repeat selected", can_fetch=False)
            return
        snap = load_cached(name, self._current_cons_length,
                           "dfam", self.store.cache_dir)
        if snap is None:
            panel.set_status(
                "Dfam: not checked yet — features will be looked up on Run "
                "when annotation is enabled.", can_fetch=True)
            return
        pv = FeatureProvenance.from_dict(snap.get("provenance") or {})
        n = len(snap.get("features") or [])
        if pv.compatibility == Compatibility.VERIFIED.value:
            panel.set_status(
                f"Dfam {pv.accession} ({pv.database_version}): verified, "
                f"{n} feature(s), cached.", can_fetch=True)
        elif pv.compatibility == Compatibility.INCOMPATIBLE.value:
            panel.set_status(
                f"Dfam ({pv.database_version}): incompatible consensus — "
                "features withheld.", can_fetch=True)
        else:
            panel.set_status(
                f"Dfam ({pv.database_version}): no matching family.",
                can_fetch=True)

    def _on_annotation_fetch(self, refresh: bool) -> None:
        name = self.selection.te.current_repeat()
        if not name or self._current_cons_length <= 0:
            return
        panel = self.selection.annotation
        panel.set_status("Checking Dfam…", can_fetch=False)
        worker = AnnotationLookupWorker(
            AnnotationConfig(enabled=True, provider="dfam"),
            name, self._current_cons_length, self.store.cache_dir,
            refresh=refresh,
        )
        thread = start_in_thread(worker, self)
        self._threads.append((thread, worker))
        worker.finished.connect(self._on_annotation_done, Qt.QueuedConnection)
        worker.failed.connect(self._on_annotation_failed, Qt.QueuedConnection)
        thread.start()

    def _on_annotation_done(self, fs) -> None:
        self._update_annotation_status()
        self.status_label.setText(f"Annotation: {fs.status}")

    def _on_annotation_failed(self, msg: str) -> None:
        self.selection.annotation.set_status(
            f"Annotation lookup failed: {msg}", can_fetch=True)

    # -- consensus sequence -------------------------------------------------

    def _update_sequence_status(self) -> None:
        """Cache/local-only availability check (fast, no network)."""
        panel = self.selection.sequence
        name = self.selection.te.current_repeat()
        if not name or self._current_cons_length <= 0:
            panel.set_status("No repeat selected", can_check=False)
            return
        seq_cfg = panel.sequence_config()
        if seq_cfg.source == "none":
            panel.set_status("No sequence source.", can_check=False)
            return
        if seq_cfg.source in ("library", "fasta") and not seq_cfg.path:
            panel.set_status("Choose a local FASTA/library file (Browse…).",
                             can_check=False)
            return
        from ..core.sequence.resolve import resolve_sequence

        # cache/local resolution only — the Check button does network work
        res = resolve_sequence(seq_cfg, name, self._current_cons_length,
                               cache_dir=self.store.cache_dir,
                               allow_network=False)
        if res.verified:
            pv = res.sequence.provenance
            panel.set_status(
                f"Verified: {res.detail} — provider {pv.provider}"
                + (f" ({pv.source_version})" if pv.source_version else ""),
                can_check=True)
        elif seq_cfg.source == "dfam" and res.status == "unavailable":
            panel.set_status(
                "Dfam: not checked yet — the sequence will be looked up on "
                "Run, or use Check source now.", can_check=True)
        else:
            panel.set_status(f"{res.status}: {res.detail}", can_check=True)

    def _on_sequence_check(self, refresh: bool) -> None:
        name = self.selection.te.current_repeat()
        if not name or self._current_cons_length <= 0:
            return
        panel = self.selection.sequence
        panel.set_status("Checking sequence source…", can_check=False)
        worker = SequenceLookupWorker(
            panel.sequence_config(), name, self._current_cons_length,
            self.store.cache_dir, refresh=refresh,
        )
        thread = start_in_thread(worker, self)
        self._threads.append((thread, worker))
        worker.finished.connect(self._on_sequence_done, Qt.QueuedConnection)
        worker.failed.connect(self._on_sequence_failed, Qt.QueuedConnection)
        thread.start()

    def _on_sequence_done(self, res) -> None:
        self._update_sequence_status()
        self.status_label.setText(f"Sequence: {res.status} — {res.detail}")

    def _on_sequence_failed(self, msg: str) -> None:
        self.selection.sequence.set_status(
            f"Sequence lookup failed: {msg}", can_check=True)

    # -- project save/load -------------------------------------------------

    def collect_config(self) -> AnalysisConfig:
        cfg = AnalysisConfig(
            assembly=self.selection.genome.current(),
            repeat=RepeatSelection(name=self._repeat_for_config()),
            tracks=self.tracks.track_configs(),
            filters=self.selection.filters.filter_config(),
        )
        if self.results.result is not None:
            cfg.aggregation = self.results.result.config.aggregation
        base = self._project_base
        if base is not None:
            cfg.aggregation = copy.deepcopy(base.aggregation)
            cfg.output = copy.deepcopy(base.output)
            cfg.chrom_alias = base.chrom_alias
            cfg.plot.dpi = base.plot.dpi
        cfg.plot.y_axis = self.results.yaxis_combo.currentText()
        cfg.plot.normalization = self.results.norm_combo.currentText()
        cfg.plot.show_sem = self.results.sem_check.isChecked()
        cfg.plot.show_replicates = self.results.reps_check.isChecked()
        if self._plot_style is not None:
            cfg.style = self._plot_style
        self._plot_style = cfg.style  # dialog edits mutate this in place
        panel = self.selection.annotation
        cfg.annotations = AnnotationConfig(
            enabled=panel.enable_check.isChecked(),
            # The GUI has no provider or 'required' control: an opened
            # project's values are written back unchanged (Windows LT-05:
            # provider 'none' was saved as 'dfam'); a new project keeps
            # the model defaults.
            provider=(base.annotations.provider if base is not None
                      else AnnotationConfig.provider),
            required=(base.annotations.required if base is not None
                      else AnnotationConfig.required),
            user_features=panel.user_feature_records(),
            user_features_file=panel.project_features_file(),
            feature_files=panel.feature_file_entries(),
            show_in_plots=panel.show_check.isChecked(),
        )
        cfg.sequence = self.selection.sequence.sequence_config()
        self.results.loci_tab.collect_into(cfg)
        if self.results.result is not None:
            # preserve the browser's Show-sequence toggle across runs
            cfg.sequence.show_track = \
                self.results.result.config.sequence.show_track
        return cfg

    def _repeat_for_config(self) -> str:
        """The selected repeat; while the open project's reference (or its
        repeat) is unavailable, the project's own repeat name is kept so a
        save writes back what was requested — never another assembly's."""
        name = self.selection.te.current_repeat()
        base = self._project_base
        if (not name and base is not None
                and base.assembly == self.selection.genome.current()):
            return base.repeat.name
        return name

    def apply_config(self, cfg: AnalysisConfig) -> bool:
        """Make ``cfg`` the active project. Returns False when its repeat
        is not available in the installed annotation.

        Everything that belongs to the previously shown analysis is
        dropped first: its result (and with it the locus selection, the
        applied subset and the inspector), and the TE search filter.
        Only the new project's own saved state is restored.
        """
        self._project_base = cfg
        self._invalidate_result()
        self.selection.genome.set_current(cfg.assembly)
        found = self.selection.te.select_repeat(cfg.repeat.name)
        if not found:
            self._repeat_annotation = None
            self.selection.filters.show_counts(None)
        self.selection.filters.apply_filter_config(cfg.filters)
        self.tracks.set_track_configs(cfg.tracks)
        self.results.yaxis_combo.setCurrentText(cfg.plot.y_axis)
        self.results.norm_combo.setCurrentText(cfg.plot.normalization)
        self.results.sem_check.setChecked(cfg.plot.show_sem)
        self.results.reps_check.setChecked(cfg.plot.show_replicates)
        self._plot_style = cfg.style
        panel = self.selection.annotation
        panel.enable_check.setChecked(cfg.annotations.enabled)
        panel.show_check.setChecked(cfg.annotations.show_in_plots)
        panel.set_user_feature_records(cfg.annotations.user_features)
        panel.set_feature_file_entries(cfg.annotations.feature_files)
        panel.set_project_features_file(cfg.annotations.user_features_file)
        self.selection.sequence.apply_sequence_config(cfg.sequence)
        self.results.loci_tab.apply_loci_config(cfg.loci)
        return found

    def save_project(self):
        try:
            cfg = self.collect_config()
            cfg.validate()
        except Exception as e:  # noqa: BLE001 - validation message to user
            QMessageBox.warning(self, "Incomplete project", str(e))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save TEscope project", "analysis.yaml",
            "TEscope project (*.yaml *.yml *.json)",
        )
        if path:
            save_config(cfg, path)
            self.status_label.setText(f"Project saved: {path}")

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open TEscope project", "", "TEscope project (*.yaml *.yml *.json)"
        )
        if not path:
            return
        try:
            cfg = load_config(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot open project", str(e))
            return
        found = self.apply_config(cfg)
        changed = self.selection.annotation.changed_feature_files()
        if found and changed:
            # the recorded checksum is kept; never silently re-blessed.
            # The warning leads the message: the status line is elided
            # on the right, and a long project path must not hide it.
            self._set_status_state("warn")
            self.status_label.setText(
                f"{len(changed)} feature file(s) changed since attached "
                "(SHA-256 differs from the project; see Feature files) — "
                f"project loaded: {path}")
            return
        if found:
            self._set_status_state("ok")
            self.status_label.setText(f"Project loaded: {path}")
            return
        self._set_status_state("warn")
        if not self.store.is_installed(cfg.assembly):
            if self.selection.genome.is_known(cfg.assembly):
                how = "use Download annotation"
            else:
                how = (f"use Import custom… with that RepeatMasker file and "
                       f"the name '{cfg.assembly}'")
            why = (f"the reference annotation for '{cfg.assembly}' is not "
                   f"installed on this computer ({how}). Nothing from the "
                   "previously selected assembly is used; Run analysis stays "
                   "blocked until it is installed")
        else:
            why = (f"repeat '{cfg.repeat.name}' is not in the installed "
                   f"'{cfg.assembly}' annotation")
        if changed:
            why += (f"; also, {len(changed)} feature file(s) changed since "
                    "attached (SHA-256 differs from the project)")
        self.status_label.setText(
            f"Project loaded: {path} — {why}")
        QMessageBox.warning(
            self, "Project loaded with a missing reference",
            f"The project was loaded, but {why}.\n\n"
            "After installing or importing that annotation the project's "
            "repeat is selected again; if it is not, open the project "
            "again.")

    # -- analysis ----------------------------------------------------------

    def run_analysis(self):
        try:
            cfg = self.collect_config()
            cfg.validate()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Cannot run", str(e))
            return
        if not self.store.is_installed(cfg.assembly):
            QMessageBox.warning(
                self, "Cannot run",
                self._missing_reference_text(cfg.assembly) + ".",
            )
            return
        self.run_btn.setEnabled(False)
        self.progress.setVisible(True)
        self._run_epoch = self._inputs_epoch
        self._run_inputs = analysis_inputs(cfg)
        self._pending_identity = (cfg.assembly, cfg.repeat.name)
        worker = AnalysisWorker(cfg, self.store)
        thread = start_in_thread(worker, self)
        self._threads.append((thread, worker))
        # bound-method slots + QueuedConnection: see _run_fetch for why
        worker.progress.connect(self._on_analysis_progress, Qt.QueuedConnection)
        worker.finished.connect(self._on_result, Qt.QueuedConnection)
        worker.failed.connect(self._on_failed, Qt.QueuedConnection)
        thread.start()

    def _on_analysis_progress(self, msg: str, step: int, total: int):
        self._set_status_state("running")
        self.progress.setRange(0, total)
        self.progress.setValue(step)
        self.status_label.setText(msg)

    def _on_result(self, result: AnalysisResult):
        self.run_btn.setEnabled(True)
        self.progress.setVisible(False)
        current_run = self._run_epoch == self._inputs_epoch
        self._pending_identity = None
        if not current_run:
            # the inputs were replaced while it ran: never show it as theirs
            self._set_status_state("warn")
            self.status_label.setText(
                f"An analysis of {result.repeat_name} on "
                f"{result.config.assembly} finished after the settings were "
                "changed; its result was discarded — Run analysis again")
            return
        self.results.show_result(result)
        self._shown_result = result
        self._shown_inputs = self._run_inputs
        msg = (
            f"{result.repeat_name}: {result.n_selected:,}/{result.n_annotated:,} "
            "copies analyzed"
        )
        if result.warnings:
            # non-modal by design: notes are informational and already appear
            # in the QC tab; a blocking dialog per run is unnecessary friction
            msg += f"  —  {len(result.warnings)} note(s), see QC tab"
            self._set_status_state("warn")
        else:
            self._set_status_state("ok")
        self.status_label.setText(msg)

    def _on_failed(self, message: str):
        self.run_btn.setEnabled(True)
        self.progress.setVisible(False)
        self._pending_identity = None
        had_result = self.results.result is not None
        # a refused run must not leave an earlier result looking like its
        # outcome (X01): clear it; nothing is exportable until a run succeeds
        self._invalidate_result(
            "Analysis failed — no result is shown. Fix the reported problem "
            "and Run analysis again.")
        self._set_status_state("error")
        self.status_label.setText("Analysis failed — no result is shown")
        note = ("No result is shown: the previous result was cleared because "
                "it does not reflect these settings." if had_result
                else "No result is shown.")
        QMessageBox.critical(self, "Analysis failed", f"{message}\n\n{note}")

    def _about(self):
        from .widgets.about_dialog import AboutDialog

        AboutDialog(self).exec()
