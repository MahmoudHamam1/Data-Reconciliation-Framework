"""Data loader for reading source and target CSV files."""

import logging
from typing import Iterator

import pandas as pd

logger = logging.getLogger(__name__)


class Loader:
    """Load CSV files with support for full and chunked reading."""

    def load_full(self, path: str) -> pd.DataFrame:
        """Load entire CSV into memory. Used for small datasets.

        Tries UTF-8 encoding first, falls back to latin-1 on encoding errors.

        Raises:
            FileNotFoundError: If the file does not exist at the given path.
        """
        try:
            return pd.read_csv(path, encoding="utf-8")
        except FileNotFoundError:
            raise FileNotFoundError(f"Data file not found: {path}")
        except UnicodeDecodeError:
            logger.warning(
                "UTF-8 decoding failed for '%s', falling back to latin-1", path
            )
            return pd.read_csv(path, encoding="latin-1")

    def load(
        self, path: str, chunk_size: int | None = None
    ) -> pd.DataFrame | Iterator[pd.DataFrame]:
        """Load a CSV file. If chunk_size is set, returns an iterator of DataFrames.

        Args:
            path: Path to the CSV file.
            chunk_size: If set, number of rows per chunk. Returns an iterator.

        Returns:
            A single DataFrame when chunk_size is None, or an iterator of
            DataFrames when chunk_size is provided.

        Raises:
            FileNotFoundError: If the file does not exist at the given path.
        """
        if chunk_size is None:
            return self.load_full(path)

        # Validate file exists before returning the iterator
        try:
            with open(path, encoding="utf-8"):
                pass
        except FileNotFoundError:
            raise FileNotFoundError(f"Data file not found: {path}")

        return self._chunked_reader(path, chunk_size)

    def _chunked_reader(
        self, path: str, chunk_size: int
    ) -> Iterator[pd.DataFrame]:
        """Yield DataFrames in chunks, handling mid-stream errors gracefully."""
        chunk_offset = 0
        reader = pd.read_csv(path, chunksize=chunk_size, encoding="utf-8")

        while True:
            try:
                chunk = next(reader)
                yield chunk
                chunk_offset += 1
            except StopIteration:
                break
            except UnicodeDecodeError:
                logger.warning(
                    "UTF-8 decoding failed for '%s' at chunk %d, "
                    "retrying with latin-1",
                    path,
                    chunk_offset,
                )
                # Restart from the beginning with latin-1 encoding
                reader = pd.read_csv(
                    path, chunksize=chunk_size, encoding="latin-1"
                )
                # Skip already-yielded chunks
                for _ in range(chunk_offset):
                    try:
                        next(reader)
                    except StopIteration:
                        return
                # Continue yielding remaining chunks with latin-1
                while True:
                    try:
                        chunk = next(reader)
                        yield chunk
                        chunk_offset += 1
                    except StopIteration:
                        return
                    except Exception as exc:
                        logger.error(
                            "Error processing chunk at offset %d in '%s': %s",
                            chunk_offset,
                            path,
                            exc,
                        )
                        return
                return
            except Exception as exc:
                logger.error(
                    "Error processing chunk at offset %d in '%s': %s",
                    chunk_offset,
                    path,
                    exc,
                )
                chunk_offset += 1
                break
