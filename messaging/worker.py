import asyncio
from concurrent.futures import ThreadPoolExecutor

from procrastinate.contrib.django import app

MAINTENANCE_THREADS = 2


def run_worker(concurrency: int, queues: list[str] | None = None, wait: bool = True) -> None:
    async def run() -> None:
        threads = ThreadPoolExecutor(max_workers=concurrency + MAINTENANCE_THREADS)
        asyncio.get_running_loop().set_default_executor(threads)
        async with app.open_async():
            await app.run_worker_async(
                concurrency=concurrency,
                queues=queues,
                wait=wait,
                listen_notify=wait,
                install_signal_handlers=wait,
                delete_jobs="successful",
            )

    with app.replace_connector(app.connector.get_worker_connector()):
        asyncio.run(run())
