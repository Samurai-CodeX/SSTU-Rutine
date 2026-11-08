import io
from ortools.sat.python import cp_model
from sqlalchemy import create_engine, text
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from config import get_data_dir


def probe_ortools() -> bool:
    """Solves a minimal CP-SAT model to verify OR-Tools solver functionality."""
    model = cp_model.CpModel()
    x = model.new_int_var(0, 10, "x")
    y = model.new_int_var(0, 10, "y")
    model.add(x + y == 15)
    model.maximize(x)

    solver = cp_model.CpSolver()
    status = solver.solve(model)
    return status == cp_model.OPTIMAL and solver.value(x) == 10


def probe_sqlalchemy() -> bool:
    """Executes a query using an in-memory SQLite database via SQLAlchemy."""
    engine = create_engine("sqlite:///:memory:")
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 42")).scalar()
    return result == 42


def probe_reportlab() -> bool:
    """Generates an in-memory PDF using ReportLab canvas."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    c.drawString(100, 750, "Technical Probe Test")
    c.save()
    pdf_bytes = buffer.getvalue()
    return len(pdf_bytes) > 0 and pdf_bytes.startswith(b"%PDF")


def probe_storage_writability() -> bool:
    """Tests temporary file write, read, and delete in the per-user data folder without touching existing files."""
    data_dir = get_data_dir()
    probe_file = data_dir / ".write_test_probe.tmp"
    test_content = "probe_write_read_test_content_ok"

    probe_file.write_text(test_content, encoding="utf-8")
    read_content = probe_file.read_text(encoding="utf-8")
    is_valid = read_content == test_content

    if probe_file.exists():
        probe_file.unlink()

    return is_valid and not probe_file.exists()


def run_all_probes() -> dict[str, bool]:
    return {
        "ortools": probe_ortools(),
        "sqlalchemy": probe_sqlalchemy(),
        "reportlab": probe_reportlab(),
        "storage_writability": probe_storage_writability(),
    }


if __name__ == "__main__":
    results = run_all_probes()
    print("Probe Test Results:")
    for key, val in results.items():
        print(f"  {key}: {'PASSED' if val else 'FAILED'}")
