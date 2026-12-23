"""Process pipes and links that behave the same on Windows, macOS and Linux."""
import os
from pathlib import Path
import threading


def read_line(process, timeout=10):
    lines = []
    reader = threading.Thread(target=lambda: lines.append(process.stdout.readline()), daemon=True)
    reader.start()
    reader.join(timeout)
    if not lines:
        raise AssertionError(f'Process did not return a line within {timeout} seconds')
    if not lines[0]:
        raise AssertionError('Process exited without returning a line: ' + process.stderr.read().strip())
    return lines[0]


def make_link(link, target):
    """Symlink, or on Windows a directory junction, which needs no privilege."""
    if os.name == 'nt':
        import _winapi
        target = Path(target)
        _winapi.CreateJunction(str(target if target.is_dir() else target.parent), str(link))
    else:
        Path(link).symlink_to(target)
