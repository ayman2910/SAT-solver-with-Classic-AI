"""Generate the academic PDF report CSE422_Assignment2_Report.pdf from benchmark outputs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import platform

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#1A365D")
SLATE = colors.HexColor("#2D3748")
BODY_TEXT = colors.HexColor("#1A202C")
MUTED = colors.HexColor("#4A5568")
LIGHT_BG = colors.HexColor("#F7FAFC")
CALLOUT_BG = colors.HexColor("#EDF2F7")
BORDER_GRAY = colors.HexColor("#CBD5E0")
ACCENT_TEAL = colors.HexColor("#1B9E77")
ACCENT_ORANGE = colors.HexColor("#D95F02")


class NumberedCanvas(canvas.Canvas):
    """Canvas that renders running headers/footers with 'Page X of Y' numbering."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_header_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_header_footer(self, total_pages: int) -> None:
        page_num = self._pageNumber
        width, height = letter
        margin = 0.75 * inch

        self.saveState()
        # Running header on pages 2+
        if page_num > 1:
            self.setFont("Helvetica", 8.5)
            self.setFillColor(MUTED)
            self.drawString(margin, height - 0.50 * inch, "CSE 422 — Assignment 2: Local Search for 3-SAT")
            self.drawRightString(width - margin, height - 0.50 * inch, "SATLIB uf20-91 Benchmark")
            self.setStrokeColor(BORDER_GRAY)
            self.setLineWidth(0.6)
            self.line(margin, height - 0.56 * inch, width - margin, height - 0.56 * inch)

        # Running footer on every page
        self.setStrokeColor(BORDER_GRAY)
        self.setLineWidth(0.6)
        self.line(margin, 0.58 * inch, width - margin, 0.58 * inch)
        self.setFont("Helvetica", 8.5)
        self.setFillColor(MUTED)
        self.drawString(margin, 0.42 * inch, "Steepest-Ascent Hill Climbing vs. Simulated Annealing")
        self.drawRightString(width - margin, 0.42 * inch, f"Page {page_num} of {total_pages}")
        self.restoreState()


def build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "Title": ParagraphStyle(
            "ReportTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=17.5,
            leading=22,
            textColor=NAVY,
            alignment=TA_LEFT,
            spaceAfter=6,
        ),
        "Subtitle": ParagraphStyle(
            "ReportSubtitle",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=14,
            textColor=MUTED,
            alignment=TA_LEFT,
            spaceAfter=4,
        ),
        "Meta": ParagraphStyle(
            "ReportMeta",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9.2,
            leading=13,
            textColor=MUTED,
            alignment=TA_LEFT,
            spaceAfter=10,
        ),
        "H1": ParagraphStyle(
            "SectionH1",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=17,
            textColor=NAVY,
            spaceBefore=14,
            spaceAfter=6,
            keepWithNext=True,
        ),
        "H2": ParagraphStyle(
            "SectionH2",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=10.8,
            leading=14.5,
            textColor=SLATE,
            spaceBefore=9,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "Body": ParagraphStyle(
            "ReportBody",
            parent=base["Normal"],
            fontName="Times-Roman",
            fontSize=10.3,
            leading=14.2,
            textColor=BODY_TEXT,
            alignment=TA_JUSTIFY,
            spaceAfter=7,
        ),
        "Bullet": ParagraphStyle(
            "ReportBullet",
            parent=base["Normal"],
            fontName="Times-Roman",
            fontSize=10.1,
            leading=13.8,
            textColor=BODY_TEXT,
            alignment=TA_JUSTIFY,
            leftIndent=16,
            firstLineIndent=-10,
            spaceAfter=4,
        ),
        "AbstractTitle": ParagraphStyle(
            "AbstractTitle",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=NAVY,
            spaceAfter=3,
        ),
        "AbstractBody": ParagraphStyle(
            "AbstractBody",
            parent=base["Normal"],
            fontName="Times-Roman",
            fontSize=9.8,
            leading=13.5,
            textColor=BODY_TEXT,
            alignment=TA_JUSTIFY,
        ),
        "Caption": ParagraphStyle(
            "FigureCaption",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.8,
            leading=12.2,
            textColor=MUTED,
            alignment=TA_CENTER,
            spaceBefore=4,
            spaceAfter=10,
        ),
        "TableHeader": ParagraphStyle(
            "TableHeader",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            textColor=colors.white,
            alignment=TA_LEFT,
        ),
        "TableCell": ParagraphStyle(
            "TableCell",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.8,
            leading=11.5,
            textColor=BODY_TEXT,
            alignment=TA_LEFT,
        ),
        "TableCellBold": ParagraphStyle(
            "TableCellBold",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.5,
            textColor=BODY_TEXT,
            alignment=TA_LEFT,
        ),
    }


def make_styled_table(
    rows: list[list[Paragraph]],
    col_widths: list[float],
) -> Table:
    table = Table(rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("LINEABOVE", (0, 0), (-1, 0), 1.0, NAVY),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, NAVY),
                ("LINEBELOW", (0, -1), (-1, -1), 1.0, NAVY),
                ("INNERGRID", (0, 1), (-1, -1), 0.35, BORDER_GRAY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def scaled_image(img_path: Path, max_width: float, max_height: float) -> Image:
    with PILImage.open(img_path) as im:
        px_w, px_h = im.size
    scale = min(max_width / px_w, max_height / px_h)
    return Image(str(img_path), width=px_w * scale, height=px_h * scale)


def get_hardware_summary() -> dict[str, str]:
    """Read host CPU, RAM, OS, and Python details for the Experimental Setup table."""
    cpu_name = platform.processor() or "x86_64 Processor"
    ram_str = "Unknown"
    if platform.system() == "Windows":
        try:
            import ctypes
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            )
            cpu_name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            mem = MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(mem)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
            ram_gb = mem.ullTotalPhys / (1024**3)
            ram_str = f"{ram_gb:.2f} GB ({round(ram_gb)} GB nominal)"
        except Exception:
            pass

    return {
        "cpu": cpu_name,
        "logical_cpus": str(os.cpu_count() or "N/A"),
        "ram": ram_str,
        "os": platform.platform(),
        "python": platform.python_version(),
    }


def generate_pdf(summary_path: Path, output_pdf: Path) -> None:
    with summary_path.open("r", encoding="utf-8") as fh:
        summary = json.load(fh)

    dataset = summary["dataset"]
    repro = summary["reproducibility"]
    configs = summary["configurations"]
    hc_cfg = configs["steepest_ascent_hill_climbing"]
    sa_cfg = configs["simulated_annealing"]
    hc = summary["algorithms"]["steepest_ascent_hill_climbing"]
    sa = summary["algorithms"]["simulated_annealing"]
    hc_rt = hc["solved_runtime_ms"]
    sa_rt = sa["solved_runtime_ms"]
    sample = summary["convergence_sample"]
    hw = get_hardware_summary()

    styles = build_styles()
    margin = 0.75 * inch
    doc = SimpleDocTemplate(
        str(output_pdf),
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=0.78 * inch,
        bottomMargin=0.78 * inch,
        title="Comparative Analysis of Local Search Algorithms for 3-SAT",
        author="CSE 422 Assignment 2",
    )
    content_width = letter[0] - 2 * margin
    story: list = []

    # --- Title Block & Abstract ---
    story.append(
        Paragraph(
            "Comparative Analysis of Local Search Algorithms for 3-SAT: "
            "Steepest-Ascent Hill Climbing vs. Simulated Annealing",
            styles["Title"],
        )
    )
    story.append(Paragraph("CSE 422 — Artificial Intelligence | Assignment #2", styles["Subtitle"]))
    story.append(
        Paragraph(
            f"Benchmark: {dataset['name']} ({dataset['num_instances']:,} instances, "
            f"{dataset['num_variables']} variables, {dataset['num_clauses']} clauses) &nbsp;|&nbsp; "
            f"{dataset['runs_per_instance']} independent runs/instance ({dataset['total_runs_per_algorithm']:,} runs/algorithm)",
            styles["Meta"],
        )
    )
    story.append(HRFlowable(width="100%", thickness=1.5, color=NAVY, spaceAfter=10))

    abstract_html = (
        f"This report evaluates two single-state local search algorithms—<b>Steepest-Ascent Hill Climbing</b> "
        f"(without random restarts) and <b>Simulated Annealing</b> (with a geometric cooling schedule)—on the "
        f"complete SATLIB <font face='Courier'>uf20-91</font> benchmark of {dataset['num_instances']:,} satisfiable "
        f"3-SAT instances ({dataset['num_variables']} variables, {dataset['num_clauses']} clauses). Each algorithm was "
        f"executed for {dataset['runs_per_instance']} independent paired trials per instance "
        f"({dataset['total_runs_per_algorithm']:,} runs per solver) using deterministic seeds and an exact 2-bit "
        f"bit-sliced incremental evaluator. Without restarts, Steepest-Ascent Hill Climbing frequently stalls in "
        f"local optima, achieving a <b>{hc['success_rate_pct']:.2f}%</b> trial success rate "
        f"({hc['solved_runs']:,}/{hc['total_runs']:,}) and solving <b>{hc['unique_instances_solved']:,}/"
        f"{hc['unique_instances_total']:,}</b> unique instances ({hc['unique_instances_solved_pct']:.2f}%), with a "
        f"mean solved-run runtime of <b>{hc_rt['mean']:.4f} &plusmn; {hc_rt['std_dev']:.4f} ms</b>. By accepting "
        f"probabilistic worsening moves under geometric cooling, Simulated Annealing escapes local optima and achieves "
        f"a <b>{sa['success_rate_pct']:.2f}%</b> trial success rate ({sa['solved_runs']:,}/{sa['total_runs']:,}), "
        f"solving all <b>{sa['unique_instances_solved']:,}/{sa['unique_instances_total']:,}</b> unique instances "
        f"(<b>{sa['unique_instances_solved_pct']:.2f}%</b>) at a mean solved-run runtime of "
        f"<b>{sa_rt['mean']:.4f} &plusmn; {sa_rt['std_dev']:.4f} ms</b>. Every reported solution "
        f"({hc['verified_solutions']:,} HC and {sa['verified_solutions']:,} SA) passed independent verification "
        f"against all {dataset['num_clauses']} clauses."
    )
    abstract_box = Table(
        [[Paragraph("Abstract", styles["AbstractTitle"])], [Paragraph(abstract_html, styles["AbstractBody"])]],
        colWidths=[content_width],
    )
    abstract_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CALLOUT_BG),
                ("LINEBEFORE", (0, 0), (0, -1), 3.0, NAVY),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 2),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(abstract_box)
    story.append(Spacer(1, 4))

    # --- Section 1: Introduction ---
    story.append(Paragraph("1. Introduction", styles["H1"]))
    story.append(
        Paragraph(
            "The Boolean Satisfiability Problem (SAT) asks whether there exists a truth assignment to a set of "
            "propositional variables such that a given Boolean formula in Conjunctive Normal Form (CNF) evaluates to "
            "<i>true</i>. In <b>3-SAT</b>, each clause is a disjunction of exactly three literals (variables or their "
            "negations), and the formula is a conjunction of all clauses. Although 3-SAT is a canonical NP-complete "
            "decision problem, casting it as the optimization task MAX-3-SAT—maximizing the number of simultaneously "
            "satisfied clauses—enables stochastic local search algorithms to navigate the assignment space efficiently.",
            styles["Body"],
        )
    )
    story.append(
        Paragraph(
            "All benchmark problems are encoded in the standard <b>DIMACS CNF</b> plain-text format. Each file "
            "contains optional comment lines prefixed with <font face='Courier'>c</font>, a problem header line "
            "<font face='Courier'>p cnf &lt;variables&gt; &lt;clauses&gt;</font> specifying the dimensions, and "
            "whitespace-separated integer literals terminated by <font face='Courier'>0</font> for each clause "
            "(positive integers denote unnegated variables; negative integers denote negated literals). Our parser "
            "in <font face='Courier'>sat_solver.py</font> skips comment and header lines and halts cleanly upon "
            "encountering the SATLIB end-of-formula <font face='Courier'>%</font> marker or a trailing standalone "
            "<font face='Courier'>0</font> line.",
            styles["Body"],
        )
    )
    story.append(
        Paragraph(
            f"The experiments use the complete <b>SATLIB <font face='Courier'>uf20-91</font></b> uniform random 3-SAT "
            f"suite, consisting of <b>{dataset['num_instances']:,} satisfiable instances</b> with "
            f"<b>n = {dataset['num_variables']} variables</b> and <b>m = {dataset['num_clauses']} clauses</b> each "
            f"(clause-to-variable ratio m/n = {dataset['num_clauses'] / dataset['num_variables']:.2f}). This ratio sits "
            f"near the empirical 3-SAT phase transition (~4.26), producing rugged fitness landscapes filled with deep "
            f"local optima where greedy search frequently stalls just short of a global solution.",
            styles["Body"],
        )
    )

    # --- Section 2: Algorithm Design & Hyperparameters ---
    story.append(Paragraph("2. Algorithm Design &amp; Hyperparameters", styles["H1"]))
    story.append(Paragraph("2.1 State Representation, Objective, and Fast Bit-Sliced Evaluation", styles["H2"]))
    story.append(
        Paragraph(
            f"A candidate state is a 20-element Boolean vector assigning True or False to variables x<sub>1</sub> "
            f"through x<sub>{dataset['num_variables']}</sub>. The objective function f(x) counts the number of "
            f"satisfied clauses out of {dataset['num_clauses']}, so a global optimum satisfies f(x) = "
            f"{dataset['num_clauses']}. Both algorithms operate over the 1-flip neighborhood N(x) of Hamming distance 1 "
            f"(20 neighbors per state). To execute 10,000 benchmark trials rapidly in Python, "
            f"<font face='Courier'>sat_solver.py</font> represents per-clause satisfaction counts (0, 1, 2, or 3 "
            f"satisfied literals) using two 91-bit Python integers (<font face='Courier'>b0</font>, "
            f"<font face='Courier'>b1</font>). Unsatisfied clauses (<font face='Courier'>unsat = all_mask &amp; ~(b0 | b1)</font>) "
            f"and critical uniquely-satisfied clauses (<font face='Courier'>crit = b0 &amp; ~b1</font>) yield exact "
            f"single-flip deltas in O(1) via <font face='Courier'>(gaining &amp; unsat).bit_count() - "
            f"(losing &amp; crit).bit_count()</font>. Every claimed solution is then independently verified against the "
            f"raw parsed clauses by <font face='Courier'>verify_solution()</font>.",
            styles["Body"],
        )
    )

    story.append(Paragraph("2.2 Steepest-Ascent Hill Climbing (No Restarts)", styles["H2"]))
    story.append(
        Paragraph(
            f"Starting from a uniformly random truth assignment, Steepest-Ascent Hill Climbing evaluates all 20 "
            f"single-variable flips at each iteration and selects the variable producing the largest strictly positive "
            f"gain &Delta; &gt; 0 (breaking ties uniformly at random). To expose local-optima trapping behavior directly, "
            f"random restarts are disabled: if no neighbor improves the satisfied clause count (&Delta;<sub>best</sub> "
            f"&le; 0), the search terminates immediately at that local optimum (or plateau). The step cap is set to "
            f"<b>max_iterations = {hc_cfg['max_iterations']}</b>, giving up to {hc_cfg['max_iterations'] * 20:,} "
            f"candidate flip evaluations—matching Simulated Annealing's evaluation budget.",
            styles["Body"],
        )
    )

    story.append(Paragraph("2.3 Simulated Annealing (Geometric Cooling)", styles["H2"]))
    story.append(
        Paragraph(
            f"Starting from a random assignment at initial temperature T<sub>0</sub> = {sa_cfg['initial_temp']}, "
            f"Simulated Annealing samples one variable uniformly at random per step and computes its flip delta &Delta;. "
            f"Improving and neutral moves (&Delta; &ge; 0) are always accepted, allowing free traversal across "
            f"equal-score plateaus, while worsening moves (&Delta; &lt; 0) are accepted with Metropolis probability "
            f"p = exp(&Delta; / T). After each step, the temperature decays geometrically as T<sub>t+1</sub> = "
            f"{sa_cfg['cooling_rate']} &middot; T<sub>t</sub> until all {dataset['num_clauses']} clauses are satisfied, "
            f"T falls below T<sub>min</sub> = {sa_cfg['min_temp']}, or max_iterations = {sa_cfg['max_iterations']:,} "
            f"is reached. Keeping T<sub>0</sub> = 1.0 and stopping at T<sub>min</sub> = 0.05 concentrates every step "
            f"in the productive annealing regime (avoiding wasted random-walk steps at high T and frozen steps where "
            f"exp(&minus;1 / T) &lt; 2 &times; 10<sup>&minus;9</sup>).",
            styles["Body"],
        )
    )

    # Table 1: Hyperparameters
    t1_rows = [
        [
            Paragraph("Parameter / Property", styles["TableHeader"]),
            Paragraph("Steepest-Ascent Hill Climbing", styles["TableHeader"]),
            Paragraph("Simulated Annealing", styles["TableHeader"]),
        ],
        [
            Paragraph("Neighborhood &amp; Move Selection", styles["TableCellBold"]),
            Paragraph("All 20 1-flip neighbors evaluated; pick best &Delta; &gt; 0 (random tie-break)", styles["TableCell"]),
            Paragraph("1 random 1-flip neighbor per step; Metropolis acceptance", styles["TableCell"]),
        ],
        [
            Paragraph("Worsening / Neutral Moves", styles["TableCellBold"]),
            Paragraph("Never accepted (strict ascent &Delta; &gt; 0 only)", styles["TableCell"]),
            Paragraph("&Delta; &ge; 0 accepted; &Delta; &lt; 0 accepted with prob. exp(&Delta; / T)", styles["TableCell"]),
        ],
        [
            Paragraph("Random Restarts", styles["TableCellBold"]),
            Paragraph("Disabled (stops at first local optimum)", styles["TableCell"]),
            Paragraph("None (single trajectory per run)", styles["TableCell"]),
        ],
        [
            Paragraph("Cooling Schedule", styles["TableCellBold"]),
            Paragraph("N/A", styles["TableCell"]),
            Paragraph(
                f"Geometric: T<sub>0</sub> = {sa_cfg['initial_temp']}, "
                f"&alpha; = {sa_cfg['cooling_rate']}, T<sub>min</sub> = {sa_cfg['min_temp']}",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("Max Step / Evaluation Budget", styles["TableCellBold"]),
            Paragraph(f"{hc_cfg['max_iterations']} iterations (&le; {hc_cfg['max_iterations'] * 20:,} flip evals)", styles["TableCell"]),
            Paragraph(f"{sa_cfg['max_iterations']:,} iterations (&le; {sa_cfg['max_iterations']:,} flip evals)", styles["TableCell"]),
        ],
    ]
    story.append(
        KeepTogether(
            [
                make_styled_table(t1_rows, [content_width * 0.28, content_width * 0.36, content_width * 0.36]),
                Paragraph("Table 1: Algorithmic design and tuned hyperparameters.", styles["Caption"]),
            ]
        )
    )

    # --- Section 3: Experimental Setup ---
    story.append(Paragraph("3. Experimental Setup", styles["H1"]))
    story.append(
        Paragraph(
            f"Both solvers were benchmarked via <font face='Courier'>benchmark.py</font> across all "
            f"{dataset['num_instances']:,} sorted instances (<font face='Courier'>uf20-01.cnf</font> through "
            f"<font face='Courier'>uf20-01000.cnf</font>). Each instance was run {dataset['runs_per_instance']} times "
            f"per algorithm (5,000 trials per solver; 10,000 total trials). To guarantee exact reproducibility and "
            f"eliminate initial-state variance between algorithms, each paired trial (instance_index i &isin; [1, 1000], "
            f"run r &isin; [1, 5]) used the deterministic integer seed "
            f"<font face='Courier'>seed = RUN_BASE_SEEDS[r - 1] * 10000 + i</font> with "
            f"<font face='Courier'>RUN_BASE_SEEDS = {repro['base_seeds']}</font>, ensuring identical initial random "
            f"assignments for Hill Climbing and Simulated Annealing on every paired trial.",
            styles["Body"],
        )
    )
    story.append(
        Paragraph(
            "Wall-clock runtime for each individual run was measured in milliseconds using Python's high-resolution "
            "<font face='Courier'>time.perf_counter()</font>. In accordance with the assignment specification, "
            "<b>all reported runtime means, standard deviations, medians, and quartiles are computed strictly across "
            "solved runs only</b>—failed runs that terminate early in local optima or exhaust the step budget are "
            "explicitly excluded from runtime statistics. Raw per-trial records are stored in "
            "<font face='Courier'>results/raw_runs.csv</font> and aggregated metrics in "
            "<font face='Courier'>results/summary.json</font>.",
            styles["Body"],
        )
    )

    t2_rows = [
        [Paragraph("Environment Component", styles["TableHeader"]), Paragraph("Specification", styles["TableHeader"])],
        [Paragraph("Processor (CPU)", styles["TableCellBold"]), Paragraph(f"{hw['cpu']} ({hw['logical_cpus']} logical CPUs)", styles["TableCell"])],
        [Paragraph("System Memory (RAM)", styles["TableCellBold"]), Paragraph(hw["ram"], styles["TableCell"])],
        [Paragraph("Operating System", styles["TableCellBold"]), Paragraph(hw["os"], styles["TableCell"])],
        [Paragraph("Python Runtime", styles["TableCellBold"]), Paragraph(f"Python {hw['python']} (standard library bit-sliced solvers)", styles["TableCell"])],
        [Paragraph("Timing &amp; Verification", styles["TableCellBold"]), Paragraph("time.perf_counter() (solved runs only); raw-clause verify_solution()", styles["TableCell"])],
    ]
    story.append(
        KeepTogether(
            [
                make_styled_table(t2_rows, [content_width * 0.30, content_width * 0.70]),
                Paragraph("Table 2: Hardware and software experimental environment.", styles["Caption"]),
            ]
        )
    )

    # --- Section 4: Results & Comparison ---
    story.append(Paragraph("4. Results &amp; Comparison", styles["H1"]))
    story.append(
        Paragraph(
            "Table 3 summarizes the full 1,000-instance benchmark results loaded directly from "
            "<font face='Courier'>results/summary.json</font>. Every solution reported by either algorithm "
            f"({hc['verified_solutions']:,} for Hill Climbing and {sa['verified_solutions']:,} for Simulated Annealing) "
            "passed independent clause-by-clause verification.",
            styles["Body"],
        )
    )

    t3_rows = [
        [
            Paragraph("Metric", styles["TableHeader"]),
            Paragraph("Steepest-Ascent HC", styles["TableHeader"]),
            Paragraph("Simulated Annealing", styles["TableHeader"]),
        ],
        [
            Paragraph("Total Trials Executed", styles["TableCellBold"]),
            Paragraph(f"{hc['total_runs']:,}", styles["TableCell"]),
            Paragraph(f"{sa['total_runs']:,}", styles["TableCell"]),
        ],
        [
            Paragraph("Solved Runs / Trial Success Rate", styles["TableCellBold"]),
            Paragraph(f"{hc['solved_runs']:,} / {hc['total_runs']:,} (<b>{hc['success_rate_pct']:.2f}%</b>)", styles["TableCell"]),
            Paragraph(f"{sa['solved_runs']:,} / {sa['total_runs']:,} (<b>{sa['success_rate_pct']:.2f}%</b>)", styles["TableCell"]),
        ],
        [
            Paragraph("Verified Solutions (91/91 Clauses)", styles["TableCellBold"]),
            Paragraph(f"{hc['verified_solutions']:,} / {hc['solved_runs']:,} (100.00%)", styles["TableCell"]),
            Paragraph(f"{sa['verified_solutions']:,} / {sa['solved_runs']:,} (100.00%)", styles["TableCell"]),
        ],
        [
            Paragraph("Unique Instances Solved (&ge; 1 of 5 Runs)", styles["TableCellBold"]),
            Paragraph(f"{hc['unique_instances_solved']:,} / {hc['unique_instances_total']:,} (<b>{hc['unique_instances_solved_pct']:.2f}%</b>)", styles["TableCell"]),
            Paragraph(f"{sa['unique_instances_solved']:,} / {sa['unique_instances_total']:,} (<b>{sa['unique_instances_solved_pct']:.2f}%</b>)", styles["TableCell"]),
        ],
        [
            Paragraph("Solved Runtime Mean &plusmn; SD (ms)*", styles["TableCellBold"]),
            Paragraph(f"<b>{hc_rt['mean']:.4f} &plusmn; {hc_rt['std_dev']:.4f}</b>", styles["TableCell"]),
            Paragraph(f"<b>{sa_rt['mean']:.4f} &plusmn; {sa_rt['std_dev']:.4f}</b>", styles["TableCell"]),
        ],
        [
            Paragraph("Solved Runtime Median [Q25, Q75] (ms)*", styles["TableCellBold"]),
            Paragraph(f"{hc_rt['median']:.4f} [{hc_rt['q25']:.4f}, {hc_rt['q75']:.4f}]", styles["TableCell"]),
            Paragraph(f"{sa_rt['median']:.4f} [{sa_rt['q25']:.4f}, {sa_rt['q75']:.4f}]", styles["TableCell"]),
        ],
        [
            Paragraph("Solved Runtime Min / Max (ms)*", styles["TableCellBold"]),
            Paragraph(f"{hc_rt['min']:.4f} / {hc_rt['max']:.4f}", styles["TableCell"]),
            Paragraph(f"{sa_rt['min']:.4f} / {sa_rt['max']:.4f}", styles["TableCell"]),
        ],
        [
            Paragraph("Avg Satisfied Clauses (All / Failed Runs)", styles["TableCellBold"]),
            Paragraph(f"{hc['avg_satisfied_clauses_all_runs']:.2f} / {hc['avg_satisfied_clauses_failed_runs']:.2f}", styles["TableCell"]),
            Paragraph(f"{sa['avg_satisfied_clauses_all_runs']:.2f} / {sa['avg_satisfied_clauses_failed_runs']:.2f}", styles["TableCell"]),
        ],
        [
            Paragraph("Avg Iterations (Solved / All Runs)", styles["TableCellBold"]),
            Paragraph(f"{hc['avg_iterations_solved_runs']:.2f} / {hc['avg_iterations_all_runs']:.2f}", styles["TableCell"]),
            Paragraph(f"{sa['avg_iterations_solved_runs']:.2f} / {sa['avg_iterations_all_runs']:.2f}", styles["TableCell"]),
        ],
        [
            Paragraph("Total Benchmark Wall-Clock Time", styles["TableCellBold"]),
            Paragraph(f"{hc['total_wall_clock_s']:.3f} s", styles["TableCell"]),
            Paragraph(f"{sa['total_wall_clock_s']:.3f} s", styles["TableCell"]),
        ],
    ]
    story.append(
        KeepTogether(
            [
                make_styled_table(t3_rows, [content_width * 0.44, content_width * 0.28, content_width * 0.28]),
                Paragraph(
                    "Table 3: Full 1,000-instance benchmark comparison (*runtime metrics strictly reflect solved runs only).",
                    styles["Caption"],
                ),
            ]
        )
    )

    # Figure 1
    fig1_path = Path("results/success_rate_comparison.png")
    story.append(
        KeepTogether(
            [
                scaled_image(fig1_path, content_width * 0.94, 3.6 * inch),
                Paragraph(
                    f"Figure 1: Success rate comparison across 5,000 paired runs and 1,000 unique instances. "
                    f"Simulated Annealing solves {sa['success_rate_pct']:.2f}% of individual trials and "
                    f"{sa['unique_instances_solved_pct']:.2f}% of all instances at least once, compared to "
                    f"{hc['success_rate_pct']:.2f}% and {hc['unique_instances_solved_pct']:.2f}% for Steepest-Ascent HC.",
                    styles["Caption"],
                ),
            ]
        )
    )

    # Figure 2
    fig2_path = Path("results/solved_runtime_comparison.png")
    story.append(
        KeepTogether(
            [
                scaled_image(fig2_path, content_width * 0.98, 3.2 * inch),
                Paragraph(
                    f"Figure 2: Runtime comparison strictly across solved runs (n={hc_rt['count']:,} for HC, "
                    f"n={sa_rt['count']:,} for SA). Left: mean runtime with &plusmn;1 SD error bars. Right: "
                    f"log-scale runtime distribution showing HC's tight basin convergence (median {hc_rt['median']:.3f} ms) "
                    f"versus SA's right-skewed annealing distribution (median {sa_rt['median']:.3f} ms).",
                    styles["Caption"],
                ),
            ]
        )
    )

    # Figure 3
    fig3_path = Path("results/convergence_curve.png")
    story.append(
        KeepTogether(
            [
                scaled_image(fig3_path, content_width * 0.96, 3.55 * inch),
                Paragraph(
                    f"Figure 3: Convergence trajectory on <font face='Courier'>{sample['instance']}</font> "
                    f"(Run {sample['run']}, Seed {sample['seed']}), starting from {sample['initial_satisfied']}/91 "
                    f"satisfied clauses. Hill Climbing climbs rapidly to {sample['hc_final_satisfied']}/91 in "
                    f"{sample['hc_iterations']} steps and halts in a local optimum, whereas Simulated Annealing accepts "
                    f"temporary worsening moves to escape multiple plateaus and reaches 91/91 at iteration "
                    f"{sample['sa_iterations']:,}.",
                    styles["Caption"],
                ),
            ]
        )
    )

    # --- Section 5: Discussion & Conclusion ---
    story.append(Paragraph("5. Discussion &amp; Conclusion", styles["H1"]))
    story.append(
        Paragraph(
            f"The experimental results demonstrate a pronounced accuracy-versus-speed trade-off rooted in the "
            f"geometry of random 3-SAT near the phase transition. <b>Steepest-Ascent Hill Climbing</b> without restarts "
            f"terminates in an average of only {hc['avg_iterations_all_runs']:.2f} iterations across all runs. When "
            f"its random starting assignment already lies inside the basin of attraction of a satisfying assignment, it "
            f"converges almost instantaneously—averaging {hc_rt['mean']:.4f} &plusmn; {hc_rt['std_dev']:.4f} ms across "
            f"the {hc['solved_runs']:,} solved trials. However, in the remaining 91.28% of runs it encounters local "
            f"optima or flat plateaus where no single-variable flip increases the satisfied clause count, stalling at "
            f"an average of {hc['avg_satisfied_clauses_failed_runs']:.2f}/91 clauses and leaving 659 of the 1,000 "
            f"instances completely unsolved across all 5 runs.",
            styles["Body"],
        )
    )
    story.append(
        Paragraph(
            f"<b>Simulated Annealing</b> overcomes this barrier through two mechanisms visible in Figure 3. First, "
            f"accepting neutral moves (&Delta; = 0) allows free exploration along equal-clause plateaus where Steepest-Ascent "
            f"HC halts. Second, the Metropolis criterion p = exp(&Delta; / T) permits controlled downhill transitions "
            f"(&Delta; &lt; 0) at early and intermediate temperatures, enabling the search to climb out of suboptimal "
            f"basins such as the {sample['hc_final_satisfied']}/91 trap on <font face='Courier'>{sample['instance']}</font> "
            f"before cooling toward exploitation. As a result, Simulated Annealing improves trial reliability by more "
            f"than 11&times; (<b>{sa['success_rate_pct']:.2f}%</b> vs. <b>{hc['success_rate_pct']:.2f}%</b>) and solves "
            f"<b>100.00%</b> of the 1,000 benchmark instances while still finishing solved runs in just "
            f"<b>{sa_rt['mean']:.4f} ms</b> on average (requiring only {sa['total_wall_clock_s']:.3f} s for all 5,000 trials).",
            styles["Body"],
        )
    )
    story.append(
        Paragraph(
            "In conclusion, while Steepest-Ascent Hill Climbing is roughly 16&times; faster on the rare runs where "
            "it succeeds (0.0346 ms vs. 0.5598 ms), its inability to escape local optima makes it unreliable as a "
            "standalone 3-SAT solver. Simulated Annealing with a well-calibrated geometric cooling schedule offers a "
            "far superior balance—delivering 100% instance coverage and 98.42% per-run reliability at sub-millisecond "
            "runtime per solved run.",
            styles["Body"],
        )
    )

    doc.build(story, canvasmaker=NumberedCanvas)


def main() -> None:
    summary_path = Path("results/summary.json")
    output_pdf = Path("CSE422_Assignment2_Report.pdf")
    generate_pdf(summary_path, output_pdf)
    size_bytes = output_pdf.stat().st_size
    size_mb = size_bytes / (1024 * 1024)
    print(f"Generated {output_pdf} ({size_bytes:,} bytes, {size_mb:.2f} MB)")
    if size_mb >= 10.0:
        raise RuntimeError(f"PDF exceeds 10 MB limit: {size_mb:.2f} MB")


if __name__ == "__main__":
    main()
