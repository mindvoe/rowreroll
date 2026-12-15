"""Terminal mode helpers (POSIX/Termux).

Subprocess plumbing on Android can leave the tty in raw/cbreak mode:

* Magisk ``su -c …`` may switch the tty to no-echo/raw for the command and
  fail to restore it — especially when our own ``pkill -9 -f <package>``
  kills the ``su`` shell (its command line contains the pattern) before it
  can clean up.
* libedit-backed ``input()`` can likewise leave settings behind.

Symptoms when that happens: ``\\n`` moves down **without** returning to
column 0 (ONLCR off), so consecutive printed lines start at the previous
line's end column (cumulative random indents), and soft-keyboard Enter
(``\\r``) is never translated to a newline (ICRNL off), so a prompt appears
to ignore Enter. :func:`restore_terminal` re-enables the cooked-mode flags;
it is cheap, a no-op for pipes/closed stdin, and safe to call liberally —
after every ``su`` subprocess, after every prompt, and before repainting.
"""

import sys

try:  # POSIX only (Termux/Android/Linux); unavailable on Windows.
    import termios
except ImportError:  # pragma: no cover - Windows
    termios = None  # type: ignore[assignment]


def restore_terminal() -> None:
    """Restore sane cooked-mode termios on stdin (no-op if not a tty)."""
    if termios is None:
        return
    try:
        fd = sys.stdin.fileno()
        attrs = termios.tcgetattr(fd)
        attrs[0] |= termios.ICRNL  # input: CR -> NL (soft-keyboard Enter)
        attrs[1] |= termios.OPOST | getattr(termios, "ONLCR", 0)  # output: NL -> CRLF
        attrs[2] |= termios.CS8 | termios.CREAD  # char size 8 bits, receiver on
        attrs[3] |= termios.ECHO | termios.ICANON | termios.ISIG  # echo, canonical, signals
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
    except Exception:
        return  # piped/closed stdin or not a tty: nothing to reset
