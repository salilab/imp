import random
import sys
import unittest
import RMF

NFRAMES = 40
NPARTICLES = 100


def get_coordinates(frame, particle):
    # All values are exactly representable as 32-bit floats
    return (frame + 0.5 * particle, 2. * frame - particle,
            0.25 * frame * particle)


def write_frames(fh):
    """Write test frames to the given RMF file or buffer.
       Each frame is about 1.4KB, so the frames span several Avro blocks
       (a block is written roughly every 16KB)."""
    fh.set_description("seek test")
    pf = RMF.ParticleFactory(fh)
    rt = fh.get_root_node()
    nodes = [rt.add_child("p%d" % i, RMF.REPRESENTATION)
             for i in range(NPARTICLES)]
    for f in range(NFRAMES):
        fh.add_frame("frame%d" % f, RMF.FRAME)
        for i, n in enumerate(nodes):
            p = pf.get(n)
            if f == 0:
                p.set_static_mass(1.0)
                p.set_static_radius(2.0)
            p.set_frame_coordinates(RMF.Vector3(*get_coordinates(f, i)))


def get_frame_orders():
    """Get orders in which to read frames, with lots of backward seeks"""
    rng = random.Random(42)
    shuffled = list(range(NFRAMES))
    rng.shuffle(shuffled)
    alternating = []
    for i in range(NFRAMES // 2):
        alternating.extend([NFRAMES - 1 - i, i])
    return {'forward': list(range(NFRAMES)),
            'reverse': list(reversed(range(NFRAMES))),
            'alternating': alternating,
            'shuffled': shuffled,
            'repeated': [5, 5, 30, 30, 4, 31, 0, 39, 0]}


def make_old_files(prefix):
    """Make the avro175_seek.* files in the test/input directory.
       These were made by running this function with RMF built with
       its old fork of Avro 1.7.5 (RMF 1.7)."""
    for suffix in ('rmf', 'rmfz'):
        fh = RMF.create_rmf_file("%s.%s" % (prefix, suffix))
        write_frames(fh)
        del fh
    bh = RMF.BufferHandle()
    fh = RMF.create_rmf_buffer(bh)
    write_frames(fh)
    del fh
    RMF.write_buffer(bh, "%s.buf" % prefix)


class Tests(unittest.TestCase):

    def check_frames(self, fh):
        self.assertEqual(fh.get_description(), "seek test")
        self.assertEqual(fh.get_number_of_frames(), NFRAMES)
        pf = RMF.ParticleConstFactory(fh)
        nodes = fh.get_root_node().get_children()
        self.assertEqual(len(nodes), NPARTICLES)
        for name, order in get_frame_orders().items():
            for f in order:
                fh.set_current_frame(RMF.FrameID(f))
                for i in (0, 1, NPARTICLES // 2, NPARTICLES - 1):
                    p = pf.get(nodes[i])
                    self.assertAlmostEqual(p.get_mass(), 1.0, delta=1e-6)
                    self.assertAlmostEqual(p.get_radius(), 2.0, delta=1e-6)
                    c = p.get_coordinates()
                    exp = get_coordinates(f, i)
                    for j in range(3):
                        self.assertAlmostEqual(
                            c[j], exp[j], delta=1e-6,
                            msg="%s order, frame %d, particle %d"
                                % (name, f, i))

    def test_file_seek(self):
        """Test reading frames from files in any order"""
        for suffix in ('rmf', 'rmfz'):
            fname = RMF._get_temporary_file_path("test_seek." + suffix)
            fh = RMF.create_rmf_file(fname)
            write_frames(fh)
            del fh
            self.check_frames(RMF.open_rmf_file_read_only(fname))

    def test_buffer_seek(self):
        """Test reading frames from in-memory buffers in any order"""
        bh = RMF.BufferHandle()
        fh = RMF.create_rmf_buffer(bh)
        write_frames(fh)
        del fh
        self.check_frames(RMF.open_rmf_buffer_read_only(bh))

    def test_old_files(self):
        """Test reading files written by RMF using Avro 1.7.5"""
        for suffix in ('rmf', 'rmfz'):
            fname = RMF._get_test_input_file_path("avro175_seek." + suffix)
            self.check_frames(RMF.open_rmf_file_read_only(fname))

    def test_old_buffer(self):
        """Test reading buffers written by RMF using Avro 1.7.5"""
        fname = RMF._get_test_input_file_path("avro175_seek.buf")
        bh = RMF.read_buffer(fname)
        self.check_frames(RMF.open_rmf_buffer_read_only(bh))


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--make-old-files':
        make_old_files(sys.argv[2])
    else:
        unittest.main()
