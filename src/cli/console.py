"""
src/cli/console.py
------------------
Shared Rich console adapter, summary table renderer, and timer helpers.
"""

import time
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Mapping, Optional, Sequence

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)
from rich.table import Table
from rich.text import Text

console = Console()
err_console = Console(stderr=True)


def print_banner(
    section: str,
    subtitle: str,
    meta_markup: Sequence[str] = (),
    border_style: str = "cyan",
    brand: str = "TIAMAT QUANT TERMINAL",
) -> None:
    grid = Table.grid(expand=True)
    grid.add_column(justify="left", ratio=3)
    grid.add_column(justify="right", ratio=2)

    title = Text()
    title.append(brand, style="bold cyan")
    title.append(" │ ", style="dim white")
    title.append(section, style="bold white")
    title.append(f"\n{subtitle}", style="dim italic")

    meta = Text.from_markup("\n".join(meta_markup)) if meta_markup else Text()
    grid.add_row(title, meta)
    console.print(Panel(grid, box=box.ROUNDED, border_style=border_style, padding=(0, 1)))
    console.print()


def print_msg(rich_markup: str, *, err: bool = False) -> None:
    target = err_console if err else console
    target.print(rich_markup)


def render_summary_table(
    title: str,
    columns: Sequence[tuple[str, Mapping[str, Any]]],
    rows: Sequence[Sequence[str]],
    *,
    border_style: str = "green",
    header_style: str = "bold green",
) -> None:
    table = Table(
        box=box.ROUNDED,
        border_style=border_style,
        show_header=True,
        header_style=header_style,
    )
    for col_name, col_kwargs in columns:
        table.add_column(col_name, **col_kwargs)
    for row in rows:
        table.add_row(*row)
    console.print(Panel(table, title=title, box=box.ROUNDED))


@contextmanager
def timed() -> Iterator[Callable[[], float]]:
    start = time.perf_counter()
    yield lambda: time.perf_counter() - start


@contextmanager
def status(rich_msg: str, spinner: str = "dots"):
    with console.status(rich_msg, spinner=spinner):
        yield


class ProgressTaskHandle:
    """Thin adapter unifying `update`/`advance` calls across Rich progress bars."""

    def __init__(self, progress: Progress, task_id: TaskID) -> None:
        self._progress = progress
        self._task_id = task_id

    def update(
        self,
        description: Optional[str] = None,
        *,
        desc: Optional[str] = None,
        advance: float = 0,
    ) -> None:
        kwargs: dict[str, Any] = {}
        label = description if description is not None else desc
        if label is not None:
            kwargs["description"] = label
        if advance:
            kwargs["advance"] = advance
        self._progress.update(self._task_id, **kwargs)

    def advance(self, step: float = 1) -> None:
        self._progress.advance(self._task_id, step)


@contextmanager
def step_progress(
    description: str, total: Optional[float] = None, download: bool = False
) -> Iterator[ProgressTaskHandle]:
    columns: list[Any] = [
        SpinnerColumn(spinner_name="dots", style="bold cyan"),
        TextColumn("[bold cyan]{task.description}"),
        BarColumn(
            bar_width=35,
            style="dim white",
            complete_style="green" if download else "bold cyan",
            finished_style="bold green",
        ),
    ]
    if download:
        columns.extend([DownloadColumn(), TransferSpeedColumn(), TimeRemainingColumn()])
    else:
        columns.extend([TaskProgressColumn(), TimeElapsedColumn()])

    with Progress(*columns, console=console, transient=False) as prog:
        task_id = prog.add_task(description, total=total)
        yield ProgressTaskHandle(prog, task_id)
