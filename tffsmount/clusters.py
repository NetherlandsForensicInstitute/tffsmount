import io
import operator
from abc import abstractmethod
from typing import TYPE_CHECKING, Iterator, Optional, Set

from tffsmount.parser import Parser

if TYPE_CHECKING:
    from _typeshed import WriteableBuffer


class ClusterChainError(ValueError):
    pass


def cluster_chain(first: Parser.Cluster) -> Iterator[Parser.Cluster]:
    if not first.is_in_volume:
        raise ClusterChainError(f"cluster {first.number:#x} is not one this volume has")
    # The driver ends a chain only at is_end_of_chain and refuses the inode over
    # any other non-cluster link, so raise rather than stop. The visited set
    # stands in for its bail-out on an endless chain.
    visited: Set[int] = set()
    current = first
    while True:
        if current.number in visited:
            raise ClusterChainError(f"cluster chain loops back to cluster {current.number}")
        visited.add(current.number)
        yield current

        following: Parser.Cluster = current.next
        if following.is_end_of_chain:
            return
        if following.is_unallocated:
            raise ClusterChainError(f"cluster {current.number} links to an unallocated cluster")
        if not following.is_in_volume:
            raise ClusterChainError(
                f"cluster {current.number} links to invalid cluster {following.number:#x}"
            )
        current = following


class ClusterChain:
    """Shared by an inode's readers so its chain is followed once; reading a file
    in pieces would otherwise be quadratic. Followed lazily, so the clusters
    before a bad link stay readable.
    """

    def __init__(self, first: Parser.Cluster):
        self.cluster_size = first.size
        # Fail on an impossible head at open; later links stay lazy.
        self._walk = cluster_chain(first)
        self._followed = [next(self._walk)]
        self._error: Optional[Exception] = None

    def _follow_next(self) -> Optional[Parser.Cluster]:
        if self._error is not None:
            # Drop earlier traceback frames so retries do not accumulate them.
            raise self._error.with_traceback(None)
        try:
            following = next(self._walk, None)
        except Exception as exc:
            # A failed generator closes; subsequent readers must still see the damage.
            self._error = exc
            raise
        if following is not None:
            self._followed.append(following)
        return following

    def cluster_at(self, index: int) -> Optional[Parser.Cluster]:
        index = operator.index(index)
        if index < 0:
            raise ValueError("cluster index must be nonnegative")
        while len(self._followed) <= index:
            if self._follow_next() is None:
                return None
        return self._followed[index]

    def __iter__(self) -> Iterator[Parser.Cluster]:
        index = 0
        while (cluster := self.cluster_at(index)) is not None:
            yield cluster
            index += 1

    @property
    def cluster_count(self) -> int:
        # Counting traverses the chain, so avoid an apparently cheap __len__.
        while self._follow_next() is not None:
            pass
        return len(self._followed)

    @property
    def byte_count(self) -> int:
        return self.cluster_count * self.cluster_size


class ReadOnlyFile(io.RawIOBase):
    _pos: int

    @property
    @abstractmethod
    def length(self) -> int: ...

    def _check_open(self) -> None:
        if self.closed:
            raise ValueError("I/O operation on closed file")

    def readable(self) -> bool:
        self._check_open()
        return True

    def seekable(self) -> bool:
        self._check_open()
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self._check_open()
        offset = operator.index(offset)
        whence = operator.index(whence)
        # SEEK_SET and SEEK_CUR must not evaluate length and traverse the chain.
        if whence == io.SEEK_SET:
            base = 0
        elif whence == io.SEEK_CUR:
            base = self._pos
        elif whence == io.SEEK_END:
            base = self.length
        else:
            raise ValueError(f"unsupported whence {whence!r}")
        position = base + offset
        if position < 0:
            raise ValueError(f"negative seek position {position}")
        self._pos = position
        return self._pos


class ClusterChainIO(ReadOnlyFile):
    """Bounded by the chain's allocation, not an inode's size; `InodeIO` is the
    inode-sized view. Being a plain seekable stream lets a Kaitai parse run
    straight over a chain.
    """

    def __init__(self, chain: ClusterChain):
        self._chain = chain
        self._pos = 0

    @property
    def length(self) -> int:
        return self._chain.byte_count

    def readinto(self, buffer: "WriteableBuffer") -> int:
        self._check_open()
        view = memoryview(buffer)
        cluster_size = self._chain.cluster_size
        done = 0
        while done < len(view):
            index, offset = divmod(self._pos + done, cluster_size)
            cluster = self._chain.cluster_at(index)
            if cluster is None:
                break
            count = min(cluster_size - offset, len(view) - done)
            view[done : done + count] = cluster.data[offset : offset + count]
            done += count
        self._pos += done
        return done
