import sys
from pathlib import Path

def rewrite_and_create_folders(filename, options):
    py_file = Path(filename)
    if not py_file.exists():
        return

    folder_name = py_file.stem  

    sql_dir = Path("migrations") / "sql" / folder_name
    sql_dir.mkdir(parents=True, exist_ok=True)

    up_file = sql_dir / "up.sql"
    down_file = sql_dir / "down.sql"

    if not up_file.exists():
        up_file.write_text(f"-- UPGRADE SQL for {folder_name}\n\n")
    if not down_file.exists():
        down_file.write_text(f"-- DOWNGRADE SQL for {folder_name}\n\n")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        rewrite_and_create_folders(sys.argv[1], {})