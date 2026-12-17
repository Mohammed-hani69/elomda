import os
import subprocess
import sys
from datetime import datetime


def backup():
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = os.environ.get("BACKUP_DIR", "/var/backups/elomda")
    os.makedirs(backup_dir, exist_ok=True)

    database_url = os.environ.get("DATABASE_URL", "")
    if database_url.startswith("postgresql"):
        output = os.path.join(backup_dir, f"elomda-{timestamp}.sql.gz")
        process = subprocess.Popen(["pg_dump", "--format=custom", "--compress=9", database_url], stdout=open(output, "wb"))
        process.wait()
        if process.returncode != 0:
            raise RuntimeError("pg_dump failed")
    else:
        source = os.environ.get("SQLITE_PATH", os.path.join("instance", "elomda.db"))
        if not os.path.isfile(source):
            raise RuntimeError(f"SQLite database not found: {source}")
        import shutil
        output = os.path.join(backup_dir, f"elomda-{timestamp}.db")
        shutil.copy2(source, output)

    print(output)


if __name__ == "__main__":
    try:
        backup()
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise
