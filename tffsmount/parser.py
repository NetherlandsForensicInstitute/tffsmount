# This is a generated file! Please edit source .ksy file and use kaitai-struct-compiler to rebuild
# type: ignore

import kaitaistruct
from kaitaistruct import KaitaiStruct, KaitaiStream, BytesIO
from enum import IntEnum


if getattr(kaitaistruct, 'API_VERSION', (0, 9)) < (0, 11):
    raise Exception("Incompatible Kaitai Struct Python API: 0.11 or later is required, but you have %s" % (kaitaistruct.__version__))

class Parser(KaitaiStruct):
    """On-disk layout of the TFFS filesystem, cross-checked against the driver.
    A note here is the driver's behaviour where it matters to a parser.
    """

    class ChecksumAlgorithm(IntEnum):
        no_checksum = 0
        crc32c = 1

    class EncryptionMode(IntEnum):
        aes_256_xts = 1
        aes_256_cts = 4
        aes_128_cbc = 5
        aes_128_cts = 6

    class PosixFileType(IntEnum):
        fifo = 4096
        chardev = 8192
        dir = 16384
        blockdev = 24576
        regular = 32768
        symlink = 40960
        socket = 49152
    def __init__(self, _io, _parent=None, _root=None):
        super(Parser, self).__init__(_io)
        self._parent = _parent
        self._root = _root or self
        self._read()

    def _read(self):
        self._raw_boot = self._io.read_bytes(512)
        _io__raw_boot = KaitaiStream(BytesIO(self._raw_boot))
        self.boot = Parser.Bootsector(_io__raw_boot, self, self._root)


    def _fetch_instances(self):
        pass
        self.boot._fetch_instances()

    class Bootsector(KaitaiStruct):
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.Bootsector, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.jmp_opcode = self._io.read_u1()
            if not  ((self.jmp_opcode == 233) or (self.jmp_opcode == 235) or (self.jmp_opcode == 73)) :
                raise kaitaistruct.ValidationNotAnyOfError(self.jmp_opcode, self._io, u"/types/bootsector/seq/0")
            self.jmp_displacement = self._io.read_bytes(2)
            self.magic = self._io.read_bytes(8)
            if not self.magic == b"\x54\x46\x46\x53\x20\x20\x20\x20":
                raise kaitaistruct.ValidationNotEqualError(b"\x54\x46\x46\x53\x20\x20\x20\x20", self.magic, self._io, u"/types/bootsector/seq/2")
            self.zeros_bios_param_block = self._io.read_bytes(53)
            self.reserved1 = self._io.read_bytes(1)
            self.bytes_per_sector_shift = self._io.read_u1()
            if not self.bytes_per_sector_shift >= 9:
                raise kaitaistruct.ValidationLessThanError(9, self.bytes_per_sector_shift, self._io, u"/types/bootsector/seq/5")
            if not self.bytes_per_sector_shift <= 12:
                raise kaitaistruct.ValidationGreaterThanError(12, self.bytes_per_sector_shift, self._io, u"/types/bootsector/seq/5")
            self.sectors_per_cluster_shift = self._io.read_u1()
            self.bits_per_cam_entry = self._io.read_u1()
            if not self.bits_per_cam_entry == 32:
                raise kaitaistruct.ValidationNotEqualError(32, self.bits_per_cam_entry, self._io, u"/types/bootsector/seq/7")
            self.reverved2 = self._io.read_bytes(4)
            self.num_reserved_sectors = self._io.read_u4le()
            self.num_reserved_plus_cam_sectors = self._io.read_u4le()
            self.total_sector_count = self._io.read_u8le()
            self.num_cam_entries = self._io.read_u8le()
            self.root_dirent_offset = self._io.read_u8le()
            self.backup_boot_sector_number = self._io.read_u4le()
            self.volume_flags = Parser.VolumeFlags(self._io, self, self._root)
            self.next_free_cluster_hint = self._io.read_u8le()
            self.reserved3 = self._io.read_bytes(8)
            self.next_inode_number = self._io.read_u4le()
            self.reserved4 = self._io.read_bytes(12)
            self.encrypt_pw_salt = self._io.read_bytes(16)
            self.checksum_type = KaitaiStream.resolve_enum(Parser.ChecksumAlgorithm, self._io.read_u1())
            self.reserved5 = self._io.read_bytes(347)
            self.crc = self._io.read_u4le()


        def _fetch_instances(self):
            pass
            self.volume_flags._fetch_instances()
            _ = self.cam
            if hasattr(self, '_m_cam'):
                pass
                self._m_cam._fetch_instances()

            _ = self.checksummed_bytes
            if hasattr(self, '_m_checksummed_bytes'):
                pass

            _ = self.root
            if hasattr(self, '_m_root'):
                pass
                self._m_root._fetch_instances()


        @property
        def block_shift(self):
            """log2 of the filesystem block size, and so of an fscrypt data unit.
            The driver takes the largest power of two that is at most
            min(cluster_size, page size) and still divides the start of the data
            area. Four arms cover its loop and the last always lands: data_start
            is a whole number of sectors, and bytes_per_sector_shift is validated
            as 9..12 against a cap of at most page_shift.
            """
            if hasattr(self, '_m_block_shift'):
                return self._m_block_shift

            self._m_block_shift = (self.block_shift_cap if self.data_start % (1 << self.block_shift_cap) == 0 else (self.block_shift_cap - 1 if self.data_start % (1 << self.block_shift_cap - 1) == 0 else (self.block_shift_cap - 2 if self.data_start % (1 << self.block_shift_cap - 2) == 0 else self.block_shift_cap - 3)))
            return getattr(self, '_m_block_shift', None)

        @property
        def block_shift_cap(self):
            if hasattr(self, '_m_block_shift_cap'):
                return self._m_block_shift_cap

            self._m_block_shift_cap = (self.bytes_per_sector_shift + self.sectors_per_cluster_shift if self.bytes_per_sector_shift + self.sectors_per_cluster_shift < self.page_shift else self.page_shift)
            return getattr(self, '_m_block_shift_cap', None)

        @property
        def block_size(self):
            if hasattr(self, '_m_block_size'):
                return self._m_block_size

            self._m_block_size = 1 << self.block_shift
            return getattr(self, '_m_block_size', None)

        @property
        def cam(self):
            if hasattr(self, '_m_cam'):
                return self._m_cam

            if self.has_valid_geometry:
                pass
                io = self._root._io
                _pos = io.pos()
                io.seek(self.num_reserved_sectors * self.sector_size)
                self._raw__m_cam = io.read_bytes(self.num_cam_sectors * self.sector_size)
                _io__raw__m_cam = KaitaiStream(BytesIO(self._raw__m_cam))
                self._m_cam = Parser.CamEntries(_io__raw__m_cam, self, self._root)
                io.seek(_pos)

            return getattr(self, '_m_cam', None)

        @property
        def cam_capacity(self):
            """How many 4-byte CAM entries physically fit in the CAM region."""
            if hasattr(self, '_m_cam_capacity'):
                return self._m_cam_capacity

            self._m_cam_capacity = self.num_cam_sectors << self.bytes_per_sector_shift - 2
            return getattr(self, '_m_cam_capacity', None)

        @property
        def checksummed_bytes(self):
            """The range covered by `crc`."""
            if hasattr(self, '_m_checksummed_bytes'):
                return self._m_checksummed_bytes

            _pos = self._io.pos()
            self._io.seek(0)
            self._m_checksummed_bytes = self._io.read_bytes(508)
            self._io.seek(_pos)
            return getattr(self, '_m_checksummed_bytes', None)

        @property
        def checksums_enabled(self):
            """The driver forces the checksum type to 0 when has_checksums is clear,
            so entry and symlink checksums exist only when this is true.
            """
            if hasattr(self, '_m_checksums_enabled'):
                return self._m_checksums_enabled

            self._m_checksums_enabled =  ((self.volume_flags.has_checksums) and (self.checksum_type == Parser.ChecksumAlgorithm.crc32c)) 
            return getattr(self, '_m_checksums_enabled', None)

        @property
        def cluster_size(self):
            if hasattr(self, '_m_cluster_size'):
                return self._m_cluster_size

            self._m_cluster_size = (1 << self.sectors_per_cluster_shift) * self.sector_size
            return getattr(self, '_m_cluster_size', None)

        @property
        def data_area_cluster_count(self):
            if hasattr(self, '_m_data_area_cluster_count'):
                return self._m_data_area_cluster_count

            self._m_data_area_cluster_count = self.usable_sector_count - self.num_reserved_plus_cam_sectors >> self.sectors_per_cluster_shift
            return getattr(self, '_m_data_area_cluster_count', None)

        @property
        def data_start(self):
            if hasattr(self, '_m_data_start'):
                return self._m_data_start

            self._m_data_start = self.num_reserved_plus_cam_sectors * self.sector_size
            return getattr(self, '_m_data_start', None)

        @property
        def device_sector_count(self):
            if hasattr(self, '_m_device_sector_count'):
                return self._m_device_sector_count

            self._m_device_sector_count = self._root._io.size() >> self.bytes_per_sector_shift
            return getattr(self, '_m_device_sector_count', None)

        @property
        def has_boot_sector_crc(self):
            """Whether `crc` holds a checksum to verify. The driver's gate may also
            require volume_flags.has_checksums; all three images set both bits, so
            nothing available separates the two. Confirm that before tightening
            this one.
            """
            if hasattr(self, '_m_has_boot_sector_crc'):
                return self._m_has_boot_sector_crc

            self._m_has_boot_sector_crc =  ((self.volume_flags.boot_sector_crc_present) and (self.checksum_type == Parser.ChecksumAlgorithm.crc32c)) 
            return getattr(self, '_m_has_boot_sector_crc', None)

        @property
        def has_valid_geometry(self):
            if hasattr(self, '_m_has_valid_geometry'):
                return self._m_has_valid_geometry

            self._m_has_valid_geometry =  ((self.num_reserved_sectors <= self.num_reserved_plus_cam_sectors) and (self.num_reserved_plus_cam_sectors <= self.usable_sector_count)) 
            return getattr(self, '_m_has_valid_geometry', None)

        @property
        def num_cam_sectors(self):
            if hasattr(self, '_m_num_cam_sectors'):
                return self._m_num_cam_sectors

            self._m_num_cam_sectors = self.num_reserved_plus_cam_sectors - self.num_reserved_sectors
            return getattr(self, '_m_num_cam_sectors', None)

        @property
        def num_clusters(self):
            """Clamped as the driver does:
            min(num_cam_entries, cam_capacity, data_area_cluster_count).
            """
            if hasattr(self, '_m_num_clusters'):
                return self._m_num_clusters

            self._m_num_clusters = (self.num_clusters_capped_by_cam if self.num_clusters_capped_by_cam < self.data_area_cluster_count else self.data_area_cluster_count)
            return getattr(self, '_m_num_clusters', None)

        @property
        def num_clusters_capped_by_cam(self):
            if hasattr(self, '_m_num_clusters_capped_by_cam'):
                return self._m_num_clusters_capped_by_cam

            self._m_num_clusters_capped_by_cam = (self.num_cam_entries if self.num_cam_entries < self.cam_capacity else self.cam_capacity)
            return getattr(self, '_m_num_clusters_capped_by_cam', None)

        @property
        def page_shift(self):
            """log2 of PAGE_SIZE on every target the driver is built for."""
            if hasattr(self, '_m_page_shift'):
                return self._m_page_shift

            self._m_page_shift = 12
            return getattr(self, '_m_page_shift', None)

        @property
        def root(self):
            if hasattr(self, '_m_root'):
                return self._m_root

            io = self._root._io
            _pos = io.pos()
            io.seek(self.root_dirent_offset)
            self._m_root = Parser.DirentrySet(io, self, self._root)
            io.seek(_pos)
            return getattr(self, '_m_root', None)

        @property
        def sector_size(self):
            if hasattr(self, '_m_sector_size'):
                return self._m_sector_size

            self._m_sector_size = 1 << self.bytes_per_sector_shift
            return getattr(self, '_m_sector_size', None)

        @property
        def usable_sector_count(self):
            if hasattr(self, '_m_usable_sector_count'):
                return self._m_usable_sector_count

            self._m_usable_sector_count = (self.total_sector_count if self.total_sector_count < self.device_sector_count else self.device_sector_count)
            return getattr(self, '_m_usable_sector_count', None)


    class CamEntries(KaitaiStruct):
        """The allocation map: entry i holds the number of the cluster that cluster i
        links to, so entry i is cluster i's `next`. bits_per_cam_entry is
        validated as 32, so an entry is four bytes and the map is this array.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.CamEntries, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.entries = []
            for i in range(self._root.boot.num_clusters):
                self.entries.append(Parser.Cluster(self._io, self, self._root))



        def _fetch_instances(self):
            pass
            for i in range(len(self.entries)):
                pass
                self.entries[i]._fetch_instances()



    class Cluster(KaitaiStruct):
        """One cluster: the number that names it, where its bytes are, and the
        cluster it links to. It is read from those four bytes, which is how a
        cluster appears on disk in both places it appears --
        direntry.first_cluster and every entry of the allocation map.
        
        Whether its bytes are contents or directory records is the caller's
        context and nothing the cluster can tell, so neither is read until asked
        for. Following a chain is clusters.cluster_chain's: the two guards that
        make it safe, a cycle and a link that is corrupt rather than terminal,
        cannot be expressed here.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.Cluster, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.number = self._io.read_u4le()


        def _fetch_instances(self):
            pass
            _ = self.as_direntry_sets
            if hasattr(self, '_m_as_direntry_sets'):
                pass
                self._m_as_direntry_sets._fetch_instances()

            _ = self.data
            if hasattr(self, '_m_data'):
                pass


        @property
        def as_direntry_sets(self):
            """These bytes as the directory records they hold, for a cluster of a
            directory's chain. Bounded by the cluster, which is sound because no
            entry set straddles one -- see direntry_sets.
            """
            if hasattr(self, '_m_as_direntry_sets'):
                return self._m_as_direntry_sets

            if self.is_in_volume:
                pass
                io = self._root._io
                _pos = io.pos()
                io.seek(self.start)
                self._raw__m_as_direntry_sets = io.read_bytes(self._root.boot.cluster_size)
                _io__raw__m_as_direntry_sets = KaitaiStream(BytesIO(self._raw__m_as_direntry_sets))
                self._m_as_direntry_sets = Parser.DirentrySets(_io__raw__m_as_direntry_sets, self, self._root)
                io.seek(_pos)

            return getattr(self, '_m_as_direntry_sets', None)

        @property
        def data(self):
            """Null for a number that is not a cluster: the map is full of numbers
            that end a chain rather than name one, and seeking to where those
            would begin lands far outside the volume.
            """
            if hasattr(self, '_m_data'):
                return self._m_data

            if self.is_in_volume:
                pass
                io = self._root._io
                _pos = io.pos()
                io.seek(self.start)
                self._m_data = io.read_bytes(self._root.boot.cluster_size)
                io.seek(_pos)

            return getattr(self, '_m_data', None)

        @property
        def is_end_of_chain(self):
            """The end-of-chain marker, and the only one: any other number past the
            last cluster is corruption rather than a terminator.
            """
            if hasattr(self, '_m_is_end_of_chain'):
                return self._m_is_end_of_chain

            self._m_is_end_of_chain = self.number == 4294967294
            return getattr(self, '_m_is_end_of_chain', None)

        @property
        def is_in_volume(self):
            """Whether this is a cluster at all, which `next` and `data` need asked
            first: a number past the last cluster has no entry in the map, and
            the two markers below are not clusters either.
            """
            if hasattr(self, '_m_is_in_volume'):
                return self._m_is_in_volume

            self._m_is_in_volume = self.number < self._root.boot.num_clusters
            return getattr(self, '_m_is_in_volume', None)

        @property
        def is_unallocated(self):
            """"Nothing allocated", which is legal as an inode's first cluster and
            nowhere else, so as a link it is corruption.
            """
            if hasattr(self, '_m_is_unallocated'):
                return self._m_is_unallocated

            self._m_is_unallocated = self.number == 4294967295
            return getattr(self, '_m_is_unallocated', None)

        @property
        def next(self):
            """This cluster's entry in the allocation map: the cluster that follows
            it in a chain, and null for a number that is not a cluster. A walk
            asks the link itself what it is, since a terminator is a number like
            any other.
            """
            if hasattr(self, '_m_next'):
                return self._m_next

            if self.is_in_volume:
                pass
                self._m_next = self._root.boot.cam.entries[self.number]

            return getattr(self, '_m_next', None)

        @property
        def size(self):
            if hasattr(self, '_m_size'):
                return self._m_size

            self._m_size = self._root.boot.cluster_size
            return getattr(self, '_m_size', None)

        @property
        def start(self):
            """Where this cluster's bytes begin in the image: the one place geometry
            becomes a position, shared by both ways of reading them.
            """
            if hasattr(self, '_m_start'):
                return self._m_start

            self._m_start = self._root.boot.data_start + self.number * self._root.boot.cluster_size
            return getattr(self, '_m_start', None)


    class DirentType(KaitaiStruct):
        """An inode's mode word, stored exactly as POSIX defines it, so `mode` is
        st_mode as stat() reports it with nothing rebuilt.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.DirentType, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.mode = self._io.read_u2le()


        def _fetch_instances(self):
            pass

        @property
        def file_type(self):
            """S_IFMT. An unnamed value comes back as the number rather than
            raising, so an inode of no known type answers false to all of these.
            """
            if hasattr(self, '_m_file_type'):
                return self._m_file_type

            self._m_file_type = KaitaiStream.resolve_enum(Parser.PosixFileType, self.mode & 61440)
            return getattr(self, '_m_file_type', None)

        @property
        def is_blockdev(self):
            if hasattr(self, '_m_is_blockdev'):
                return self._m_is_blockdev

            self._m_is_blockdev = self.file_type == Parser.PosixFileType.blockdev
            return getattr(self, '_m_is_blockdev', None)

        @property
        def is_chardev(self):
            if hasattr(self, '_m_is_chardev'):
                return self._m_is_chardev

            self._m_is_chardev = self.file_type == Parser.PosixFileType.chardev
            return getattr(self, '_m_is_chardev', None)

        @property
        def is_device(self):
            """A device node, whose `size` field holds the device number rather than
            a length. No is_socket: nothing treats a socket as other than one of
            the kinds stat_size reports as zero.
            """
            if hasattr(self, '_m_is_device'):
                return self._m_is_device

            self._m_is_device =  ((self.is_chardev) or (self.is_blockdev)) 
            return getattr(self, '_m_is_device', None)

        @property
        def is_dir(self):
            if hasattr(self, '_m_is_dir'):
                return self._m_is_dir

            self._m_is_dir = self.file_type == Parser.PosixFileType.dir
            return getattr(self, '_m_is_dir', None)

        @property
        def is_fifo(self):
            if hasattr(self, '_m_is_fifo'):
                return self._m_is_fifo

            self._m_is_fifo = self.file_type == Parser.PosixFileType.fifo
            return getattr(self, '_m_is_fifo', None)

        @property
        def is_regular(self):
            if hasattr(self, '_m_is_regular'):
                return self._m_is_regular

            self._m_is_regular = self.file_type == Parser.PosixFileType.regular
            return getattr(self, '_m_is_regular', None)

        @property
        def is_symlink(self):
            if hasattr(self, '_m_is_symlink'):
                return self._m_is_symlink

            self._m_is_symlink = self.file_type == Parser.PosixFileType.symlink
            return getattr(self, '_m_is_symlink', None)

        @property
        def permissions(self):
            """The low twelve bits: setuid, setgid, sticky and rwx for the three classes."""
            if hasattr(self, '_m_permissions'):
                return self._m_permissions

            self._m_permissions = self.mode & 4095
            return getattr(self, '_m_permissions', None)


    class Direntry(KaitaiStruct):
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.Direntry, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.len_name_raw = self._io.read_u1()
            self.name_hash = self._io.read_u2le()
            self.type = Parser.DirentType(self._io, self, self._root)
            self.inode_number = self._io.read_u8le()
            self.generation = self._io.read_u4le()
            self.nlink = self._io.read_u4le()
            self.uid = self._io.read_u4le()
            self.gid = self._io.read_u4le()
            self.size = self._io.read_u8le()
            self.cluster_count = self._io.read_u4le()
            self.first_cluster = Parser.Cluster(self._io, self, self._root)
            self.extended_flags = Parser.ExtendedFlags(self._io, self, self._root)
            self.first_extended_attr_cluster = Parser.Cluster(self._io, self, self._root)
            self.reserved = self._io.read_u4le()
            self.atime_ns = self._io.read_u4le()
            self.mtime_ns = self._io.read_u4le()
            self.ctime_ns = self._io.read_u4le()
            self.atime_s = self._io.read_u8le()
            self.mtime_s = self._io.read_u8le()
            self.ctime_s = self._io.read_u8le()
            self.name_raw = self._io.read_bytes(self.len_name_raw)


        def _fetch_instances(self):
            pass
            self.type._fetch_instances()
            self.first_cluster._fetch_instances()
            self.extended_flags._fetch_instances()
            self.first_extended_attr_cluster._fetch_instances()

        @property
        def allocated_size(self):
            """Zero for a directory, whose cluster_count is not maintained:
            the driver measures one by the length of its chain.
            """
            if hasattr(self, '_m_allocated_size'):
                return self._m_allocated_size

            self._m_allocated_size = self.cluster_count * self._root.boot.cluster_size
            return getattr(self, '_m_allocated_size', None)

        @property
        def crypto_context(self):
            """The inode's fscrypt context, or null when it is not encrypted."""
            if hasattr(self, '_m_crypto_context'):
                return self._m_crypto_context

            self._m_crypto_context = self._parent.inline_crypto_context
            return getattr(self, '_m_crypto_context', None)

        @property
        def flags(self):
            """The set's flag word; some of its bits describe the inode."""
            if hasattr(self, '_m_flags'):
                return self._m_flags

            self._m_flags = self._parent.flags
            return getattr(self, '_m_flags', None)

        @property
        def has_allocation(self):
            """Whether the inode has any clusters. Having none is legal -- a
            zero-length file -- where the same value as a *link* is corruption.
            """
            if hasattr(self, '_m_has_allocation'):
                return self._m_has_allocation

            self._m_has_allocation = (not (self.first_cluster.is_unallocated))
            return getattr(self, '_m_has_allocation', None)

        @property
        def has_valid_symlink_size(self):
            if hasattr(self, '_m_has_valid_symlink_size'):
                return self._m_has_valid_symlink_size

            self._m_has_valid_symlink_size =  (((not (self.type.is_symlink))) or ((not (self.extended_flags.has_crc_prefix))) or (self.size >= 4)) 
            return getattr(self, '_m_has_valid_symlink_size', None)

        @property
        def hidden_from_listing(self):
            if hasattr(self, '_m_hidden_from_listing'):
                return self._m_hidden_from_listing

            self._m_hidden_from_listing = self.flags.hidden_from_listing
            return getattr(self, '_m_hidden_from_listing', None)

        @property
        def indirect_offset(self):
            """Offset of the real entry in $TFFS_Indirect_Inodes, if is_indirect."""
            if hasattr(self, '_m_indirect_offset'):
                return self._m_indirect_offset

            self._m_indirect_offset = self.generation
            return getattr(self, '_m_indirect_offset', None)

        @property
        def is_dir(self):
            if hasattr(self, '_m_is_dir'):
                return self._m_is_dir

            self._m_is_dir = self.type.is_dir
            return getattr(self, '_m_is_dir', None)

        @property
        def is_encrypted(self):
            if hasattr(self, '_m_is_encrypted'):
                return self._m_is_encrypted

            self._m_is_encrypted = self.flags.is_encrypted
            return getattr(self, '_m_is_encrypted', None)

        @property
        def is_indirect(self):
            if hasattr(self, '_m_is_indirect'):
                return self._m_is_indirect

            self._m_is_indirect = self.flags.is_indirect
            return getattr(self, '_m_is_indirect', None)

        @property
        def is_root(self):
            """The root holds an entry for itself, carrying the volume label, which
            both of the driver's walks skip.
            """
            if hasattr(self, '_m_is_root'):
                return self._m_is_root

            self._m_is_root = self.inode_number == 2
            return getattr(self, '_m_is_root', None)

        @property
        def rdev_major(self):
            """Only meaningful when type.is_device."""
            if hasattr(self, '_m_rdev_major'):
                return self._m_rdev_major

            self._m_rdev_major = self.size & 4294967295
            return getattr(self, '_m_rdev_major', None)

        @property
        def rdev_minor(self):
            """Only meaningful when type.is_device."""
            if hasattr(self, '_m_rdev_minor'):
                return self._m_rdev_minor

            self._m_rdev_minor = self.size >> 32
            return getattr(self, '_m_rdev_minor', None)

        @property
        def stat_size(self):
            """stat()'s size, for every inode that can answer from its own entry: a
            special inode keeps an i_size of zero and a device node's `size` is a
            device number, so neither reports it. A directory is the kind left
            out, since only a walk of its chain can measure it.
            """
            if hasattr(self, '_m_stat_size'):
                return self._m_stat_size

            if self.has_valid_symlink_size:
                pass
                self._m_stat_size = (self.symlink_target_size if self.type.is_symlink else (self.size if self.type.is_regular else 0))

            return getattr(self, '_m_stat_size', None)

        @property
        def symlink_target_size(self):
            """What stat() reports as a symlink's size: `size` counts the
            optional crc prefix the target is stored behind, which is not part of
            the target. Needs no read of the chain. Only meaningful for a symlink.
            """
            if hasattr(self, '_m_symlink_target_size'):
                return self._m_symlink_target_size

            if self.has_valid_symlink_size:
                pass
                self._m_symlink_target_size = (self.size - 4 if self.extended_flags.has_crc_prefix else self.size)

            return getattr(self, '_m_symlink_target_size', None)


    class DirentryFlags(KaitaiStruct):
        """The flag word at the head of an entry set, which is about the set rather
        than the inode in it; extended_flags is the inode's own.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.DirentryFlags, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.val = self._io.read_u2le()


        def _fetch_instances(self):
            pass

        @property
        def dos_attributes(self):
            """bit0 read-only, bit1 hidden, bit2 system, bit3 archive."""
            if hasattr(self, '_m_dos_attributes'):
                return self._m_dos_attributes

            self._m_dos_attributes = self.val & 15
            return getattr(self, '_m_dos_attributes', None)

        @property
        def has_checksum(self):
            """A crc32c in the last four bytes of the final slot, written only when
            the volume has checksums enabled -- so verifying needs both.
            """
            if hasattr(self, '_m_has_checksum'):
                return self._m_has_checksum

            self._m_has_checksum = self.val & 1024 != 0
            return getattr(self, '_m_has_checksum', None)

        @property
        def has_inline_crypto_context(self):
            if hasattr(self, '_m_has_inline_crypto_context'):
                return self._m_has_inline_crypto_context

            self._m_has_inline_crypto_context = self.val & 2048 != 0
            return getattr(self, '_m_has_inline_crypto_context', None)

        @property
        def hidden_from_listing(self):
            """Left out of listings; in practice only the indirect store."""
            if hasattr(self, '_m_hidden_from_listing'):
                return self._m_hidden_from_listing

            self._m_hidden_from_listing = self.val & 8192 != 0
            return getattr(self, '_m_hidden_from_listing', None)

        @property
        def in_use(self):
            """Otherwise TFFS_FREE_ENTRY or TFFS_NEVER_USED_ENTRY."""
            if hasattr(self, '_m_in_use'):
                return self._m_in_use

            self._m_in_use = self.val & 32768 != 0
            return getattr(self, '_m_in_use', None)

        @property
        def is_encrypted(self):
            if hasattr(self, '_m_is_encrypted'):
                return self._m_is_encrypted

            self._m_is_encrypted = self.val & 4096 != 0
            return getattr(self, '_m_is_encrypted', None)

        @property
        def is_indirect(self):
            """The real entry is in $TFFS_Indirect_Inodes at indirect_offset; this
            set carries only the link's name.
            """
            if hasattr(self, '_m_is_indirect'):
                return self._m_is_indirect

            self._m_is_indirect = self.val & 16384 != 0
            return getattr(self, '_m_is_indirect', None)


    class DirentrySet(KaitaiStruct):
        """A directory entry occupying num_slots consecutive 32-byte slots, packed
        into 512-byte records and never straddling one. A mounted driver can
        resynchronise to the next record past one that does, where this reader
        stops.
        
        The allocator grants ((len_name_raw + 0x7f) >> 5) + 1 slots: enough for the
        0x60-byte header plus the name, and one more holding the 28-byte inline
        fscrypt context at +0x00 and/or the 4-byte checksum at +0x1c.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.DirentrySet, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            if self.offset_in_cluster < 0:
                pass
                self._unnamed0 = self._io.read_bytes(0)

            self.flags = Parser.DirentryFlags(self._io, self, self._root)
            self.num_slots = self._io.read_u1()
            if self.is_readable:
                pass
                _on = self.flags.in_use
                if _on == True:
                    pass
                    self._raw_entry = self._io.read_bytes(self.num_slots * self.tffs_dir_slot_size - 3)
                    _io__raw_entry = KaitaiStream(BytesIO(self._raw_entry))
                    self.entry = Parser.Direntry(_io__raw_entry, self, self._root)
                else:
                    pass
                    self.entry = self._io.read_bytes(self.num_slots * self.tffs_dir_slot_size - 3)



        def _fetch_instances(self):
            pass
            if self.offset_in_cluster < 0:
                pass

            self.flags._fetch_instances()
            if self.is_readable:
                pass
                _on = self.flags.in_use
                if _on == True:
                    pass
                    self.entry._fetch_instances()
                else:
                    pass

            _ = self.crc
            if hasattr(self, '_m_crc'):
                pass

            _ = self.entry_len_name_raw
            if hasattr(self, '_m_entry_len_name_raw'):
                pass

            _ = self.inline_crypto_context
            if hasattr(self, '_m_inline_crypto_context'):
                pass
                self._m_inline_crypto_context._fetch_instances()

            _ = self.raw
            if hasattr(self, '_m_raw'):
                pass


        @property
        def crc(self):
            """CRC-32C over `raw`, but with a zero seed and no final XOR."""
            if hasattr(self, '_m_crc'):
                return self._m_crc

            if  ((self.is_readable) and (self.flags.in_use) and (self.flags.has_checksum)) :
                pass
                _pos = self._io.pos()
                self._io.seek((self.offset_in_cluster + self.num_slots * self.tffs_dir_slot_size) - 4)
                self._m_crc = self._io.read_u4le()
                self._io.seek(_pos)

            return getattr(self, '_m_crc', None)

        @property
        def entry_len_name_raw(self):
            """`entry.len_name_raw`, three bytes into the set, read ahead of `entry`
            because how many slots a name needs says whether `entry` is readable.
            """
            if hasattr(self, '_m_entry_len_name_raw'):
                return self._m_entry_len_name_raw

            if self.has_entry_header:
                pass
                _pos = self._io.pos()
                self._io.seek(self.offset_in_cluster + 3)
                self._m_entry_len_name_raw = self._io.read_u1()
                self._io.seek(_pos)

            return getattr(self, '_m_entry_len_name_raw', None)

        @property
        def fits_in_record(self):
            """The containment rule the driver enforces when it allocates a set and
            checks wherever it reads one. Holds on all 7166 in-use sets of the
            three available images.
            
            It is also what keeps a cluster-bounded parse inside its cluster: a
            set is read only where it fits in its record, and one that does not
            stops the parse instead. No cluster can fail to parse, whatever its
            bytes hold.
            """
            if hasattr(self, '_m_fits_in_record'):
                return self._m_fits_in_record

            self._m_fits_in_record = self.offset_in_cluster % self.record_size + self.num_slots * self.tffs_dir_slot_size <= self.record_size
            return getattr(self, '_m_fits_in_record', None)

        @property
        def has_entry_header(self):
            if hasattr(self, '_m_has_entry_header'):
                return self._m_has_entry_header

            self._m_has_entry_header =  ((self.flags.in_use) and (self.num_slots > 0) and (self.fits_in_record)) 
            return getattr(self, '_m_has_entry_header', None)

        @property
        def has_room_for_name(self):
            """Whether `entry` is big enough for the name it claims, so that an
            in-use set reaches `direntry` only when `direntry` fits; without it
            the parse raises EndOfStreamError from inside the name.
            
            The driver may require a further slot where the set carries an inline
            context or a checksum. That is unconfirmed, so it is not enforced.
            """
            if hasattr(self, '_m_has_room_for_name'):
                return self._m_has_room_for_name

            self._m_has_room_for_name =  (((not (self.flags.in_use))) or ( ((self.has_entry_header) and (self.num_slots >= self.slots_for_name)) )) 
            return getattr(self, '_m_has_room_for_name', None)

        @property
        def inline_crypto_context(self):
            """The fscrypt context, in the extra slot. The driver writes it here
            whenever it fits in 0x1c bytes and the set has a spare slot -- which
            it always does, the context being exactly 0x1c and the slot always
            allocated when the entry is created. So the "crypto.context" xattr
            fallback is unreachable on any volume the driver wrote, and all 31
            encrypted entries of ivi_adb.bin are inline.
            """
            if hasattr(self, '_m_inline_crypto_context'):
                return self._m_inline_crypto_context

            if  ((self.is_readable) and (self.flags.in_use) and (self.flags.has_inline_crypto_context)) :
                pass
                _pos = self._io.pos()
                self._io.seek(self.offset_in_cluster + (self.num_slots - 1) * self.tffs_dir_slot_size)
                self._raw__m_inline_crypto_context = self._io.read_bytes(28)
                _io__raw__m_inline_crypto_context = KaitaiStream(BytesIO(self._raw__m_inline_crypto_context))
                self._m_inline_crypto_context = Parser.FscryptContext(_io__raw__m_inline_crypto_context, self, self._root)
                self._io.seek(_pos)

            return getattr(self, '_m_inline_crypto_context', None)

        @property
        def is_readable(self):
            if hasattr(self, '_m_is_readable'):
                return self._m_is_readable

            self._m_is_readable =  ((self.num_slots > 0) and (self.fits_in_record) and (self.has_room_for_name)) 
            return getattr(self, '_m_is_readable', None)

        @property
        def offset_in_cluster(self):
            """This set's offset within its cluster, which the `pos:` instances below
            are relative to. Add where the cluster sits in its chain and it is the
            offset the driver reports and indirect_offset is measured in.
            """
            if hasattr(self, '_m_offset_in_cluster'):
                return self._m_offset_in_cluster

            self._m_offset_in_cluster = self._io.pos()
            return getattr(self, '_m_offset_in_cluster', None)

        @property
        def raw(self):
            if hasattr(self, '_m_raw'):
                return self._m_raw

            if self.is_readable:
                pass
                _pos = self._io.pos()
                self._io.seek(self.offset_in_cluster)
                self._m_raw = self._io.read_bytes(self.num_slots * self.tffs_dir_slot_size - 4)
                self._io.seek(_pos)

            return getattr(self, '_m_raw', None)

        @property
        def record_size(self):
            if hasattr(self, '_m_record_size'):
                return self._m_record_size

            self._m_record_size = 512
            return getattr(self, '_m_record_size', None)

        @property
        def slots_for_name(self):
            """Slots enough for the 0x60-byte header and the name, which is the part
            of the allocator's rule the parse itself depends on.
            """
            if hasattr(self, '_m_slots_for_name'):
                return self._m_slots_for_name

            self._m_slots_for_name = (self.entry_len_name_raw + 127 >> 5 if self.has_entry_header else 0)
            return getattr(self, '_m_slots_for_name', None)

        @property
        def tffs_dir_slot_size(self):
            if hasattr(self, '_m_tffs_dir_slot_size'):
                return self._m_tffs_dir_slot_size

            self._m_tffs_dir_slot_size = 32
            return getattr(self, '_m_tffs_dir_slot_size', None)


    class DirentrySets(KaitaiStruct):
        """One cluster of a directory: its entry sets, in the order the driver walks
        them. interface._entry_sets strings a chain's clusters together.
        
        Sets are laid down from the start of each 512-byte record, and the space
        left at the end of one is filled with a not-in-use set whose num_slots
        advances exactly to the boundary -- so a sequential read lands on every
        boundary and no set straddles one. A cluster boundary is a record
        boundary too, since bytes_per_sector_shift is validated as 9..12 and the
        record size therefore divides the cluster size. That is what makes a
        cluster a place a parse can start and stop.
        
        Offsets here are relative to the cluster. The driver measures a directory
        as one flat run of bytes, which is how a hard link's indirect_offset is
        written, and where a cluster sits in its chain is Python's to add.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.DirentrySets, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.entries = []
            i = 0
            while True:
                _ = Parser.DirentrySet(self._io, self, self._root)
                self.entries.append(_)
                if  ((_.num_slots == 0) or ((not (_.fits_in_record))) or ((not (_.has_room_for_name))) or (self._io.is_eof())) :
                    break
                i += 1


        def _fetch_instances(self):
            pass
            for i in range(len(self.entries)):
                pass
                self.entries[i]._fetch_instances()



    class ExtendedFlags(KaitaiStruct):
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.ExtendedFlags, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.val = self._io.read_u4le()


        def _fetch_instances(self):
            pass

        @property
        def has_crc_prefix(self):
            """Set on symlinks, and only when the volume has checksums enabled: the
            stored target then carries a 4-byte crc32c prefix that `size` counts.
            Not an "is a symlink" flag -- that comes from the mode.
            """
            if hasattr(self, '_m_has_crc_prefix'):
                return self._m_has_crc_prefix

            self._m_has_crc_prefix = self.val & 8 != 0
            return getattr(self, '_m_has_crc_prefix', None)

        @property
        def in_encrypted_dir(self):
            if hasattr(self, '_m_in_encrypted_dir'):
                return self._m_in_encrypted_dir

            self._m_in_encrypted_dir = self.val & 2147483648 != 0
            return getattr(self, '_m_in_encrypted_dir', None)

        @property
        def is_compressed(self):
            """Inert: both of the driver's compression paths are -EOPNOTSUPP stubs,
            so no mountable volume holds compressed data.
            """
            if hasattr(self, '_m_is_compressed'):
                return self._m_is_compressed

            self._m_is_compressed = self.val & 1 != 0
            return getattr(self, '_m_is_compressed', None)

        @property
        def no_compress(self):
            if hasattr(self, '_m_no_compress'):
                return self._m_no_compress

            self._m_no_compress = self.val & 2 != 0
            return getattr(self, '_m_no_compress', None)


    class FscryptContext(KaitaiStruct):
        """The on-disk fscrypt encryption context, 28 bytes. fscrypt requires
        exactly this size, a `format` of 1 and no `flags` bit outside the low two.
        
            derived = AES-128-ECB-Encrypt(key = nonce, plaintext = master_key)
        
        Note the inversion: the nonce is the AES key, the master key the
        plaintext. The driver looks the master key up in the keyring under
        "fscrypt:" plus master_key_descriptor in lowercase hex.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.FscryptContext, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.format = self._io.read_u1()
            self.contents_encryption_mode = KaitaiStream.resolve_enum(Parser.EncryptionMode, self._io.read_u1())
            self.filenames_encryption_mode = KaitaiStream.resolve_enum(Parser.EncryptionMode, self._io.read_u1())
            self.flags = self._io.read_u1()
            self.master_key_descriptor = self._io.read_bytes(8)
            self.nonce = self._io.read_bytes(16)


        def _fetch_instances(self):
            pass

        @property
        def contents_is_cbc(self):
            if hasattr(self, '_m_contents_is_cbc'):
                return self._m_contents_is_cbc

            self._m_contents_is_cbc = self.contents_encryption_mode == Parser.EncryptionMode.aes_128_cbc
            return getattr(self, '_m_contents_is_cbc', None)

        @property
        def contents_is_xts(self):
            if hasattr(self, '_m_contents_is_xts'):
                return self._m_contents_is_xts

            self._m_contents_is_xts = self.contents_encryption_mode == Parser.EncryptionMode.aes_256_xts
            return getattr(self, '_m_contents_is_xts', None)

        @property
        def contents_key_size(self):
            """Leading bytes of the derived key the contents cipher takes, and zero
            for a mode fscrypt does not define.
            """
            if hasattr(self, '_m_contents_key_size'):
                return self._m_contents_key_size

            self._m_contents_key_size = (64 if self.contents_is_xts else (16 if self.contents_is_cbc else 0))
            return getattr(self, '_m_contents_key_size', None)

        @property
        def filename_padding(self):
            """Encrypted names are padded to a multiple of this, with a floor of 16 bytes."""
            if hasattr(self, '_m_filename_padding'):
                return self._m_filename_padding

            self._m_filename_padding = 4 << (self.flags & 3)
            return getattr(self, '_m_filename_padding', None)

        @property
        def filenames_key_size(self):
            """The same, for the filenames cipher, which shares the derived key."""
            if hasattr(self, '_m_filenames_key_size'):
                return self._m_filenames_key_size

            self._m_filenames_key_size = (32 if self.filenames_encryption_mode == Parser.EncryptionMode.aes_256_cts else (16 if self.filenames_encryption_mode == Parser.EncryptionMode.aes_128_cts else 0))
            return getattr(self, '_m_filenames_key_size', None)

        @property
        def has_supported_flags(self):
            """Any flag outside the low two -- the padding filename_padding reads --
            is rejected by fscrypt.
            """
            if hasattr(self, '_m_has_supported_flags'):
                return self._m_has_supported_flags

            self._m_has_supported_flags = self.flags & 252 == 0
            return getattr(self, '_m_has_supported_flags', None)

        @property
        def is_supported_format(self):
            """FS_ENCRYPTION_CONTEXT_FORMAT_V1, the only one the driver reads."""
            if hasattr(self, '_m_is_supported_format'):
                return self._m_is_supported_format

            self._m_is_supported_format = self.format == 1
            return getattr(self, '_m_is_supported_format', None)

        @property
        def is_supported_mode_pair(self):
            """The two pairings fscrypt accepts. Only the first has been seen on
            media, on every encrypted entry of images/ivi_adb.bin.
            """
            if hasattr(self, '_m_is_supported_mode_pair'):
                return self._m_is_supported_mode_pair

            self._m_is_supported_mode_pair =  (( ((self.contents_encryption_mode == Parser.EncryptionMode.aes_256_xts) and (self.filenames_encryption_mode == Parser.EncryptionMode.aes_256_cts)) ) or ( ((self.contents_encryption_mode == Parser.EncryptionMode.aes_128_cbc) and (self.filenames_encryption_mode == Parser.EncryptionMode.aes_128_cts)) )) 
            return getattr(self, '_m_is_supported_mode_pair', None)


    class SymlinkTarget(KaitaiStruct):
        """What a symlink stores in its data: the target, behind a crc32c over it
        when the volume has checksums enabled. Read over the chain rather than
        cluster by cluster, no record rule keeping a target inside one.
        
        The driver verifies the prefix and passes on the rest, whose length
        stat() reports as the symlink's size. In an
        encrypted directory that rest is ciphertext under the symlink's own
        filenames key, the checksum covering it as stored.
        """
        def __init__(self, stored_size, has_crc_prefix, _io, _parent=None, _root=None):
            super(Parser.SymlinkTarget, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self.stored_size = stored_size
            self.has_crc_prefix = has_crc_prefix
            self._read()

        def _read(self):
            self._unnamed0 = self._io.read_bytes(0)
            _ = self._unnamed0
            if not  (((not (self.has_crc_prefix))) or (self.stored_size >= 4)) :
                raise kaitaistruct.ValidationExprError(self._unnamed0, self._io, u"/types/symlink_target/seq/0")
            if self.has_crc_prefix:
                pass
                self.crc = self._io.read_u4le()

            self.target = self._io.read_bytes((self.stored_size - 4 if self.has_crc_prefix else self.stored_size))


        def _fetch_instances(self):
            pass
            if self.has_crc_prefix:
                pass



    class VolumeFlags(KaitaiStruct):
        """The driver rejects any bit above 4. Bit 3 (0x08) is accepted and
        unnamed: images/ivi_adb.bin sets it (0x1d, against 0x14 on
        the other two images) and what it means has not been traced.
        """
        def __init__(self, _io, _parent=None, _root=None):
            super(Parser.VolumeFlags, self).__init__(_io)
            self._parent = _parent
            self._root = _root
            self._read()

        def _read(self):
            self.val = self._io.read_u4le()


        def _fetch_instances(self):
            pass

        @property
        def boot_sector_crc_present(self):
            if hasattr(self, '_m_boot_sector_crc_present'):
                return self._m_boot_sector_crc_present

            self._m_boot_sector_crc_present = self.val & 16 != 0
            return getattr(self, '_m_boot_sector_crc_present', None)

        @property
        def has_checksums(self):
            if hasattr(self, '_m_has_checksums'):
                return self._m_has_checksums

            self._m_has_checksums = self.val & 4 != 0
            return getattr(self, '_m_has_checksums', None)

        @property
        def is_dirty(self):
            if hasattr(self, '_m_is_dirty'):
                return self._m_is_dirty

            self._m_is_dirty = self.val & 1 != 0
            return getattr(self, '_m_is_dirty', None)

        @property
        def is_supported(self):
            if hasattr(self, '_m_is_supported'):
                return self._m_is_supported

            self._m_is_supported = self.val & 4294967264 == 0
            return getattr(self, '_m_is_supported', None)

        @property
        def no_free_cluster_hint(self):
            if hasattr(self, '_m_no_free_cluster_hint'):
                return self._m_no_free_cluster_hint

            self._m_no_free_cluster_hint = self.val & 2 != 0
            return getattr(self, '_m_no_free_cluster_hint', None)


    @property
    def indirect_inodes_dir_name(self):
        """Directory the driver creates in the root for the real entries of
        hard-linked inodes, each named by its byte offset within it. Created on
        demand, so a volume with no hard links does not have it.
        """
        if hasattr(self, '_m_indirect_inodes_dir_name'):
            return self._m_indirect_inodes_dir_name

        self._m_indirect_inodes_dir_name = u"$TFFS_Indirect_Inodes"
        return getattr(self, '_m_indirect_inodes_dir_name', None)


