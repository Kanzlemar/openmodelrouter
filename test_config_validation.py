import unittest
import omr

class TestConfigValidation(unittest.TestCase):
    def test_validation_errors(self):
        with self.assertRaisesRegex(ValueError, 'missing routes'):
            omr.configure({})
        with self.assertRaisesRegex(ValueError, 'missing protocol in r1'):
            omr.configure({'routes': {'r1': {'url': 'http://a.com/v1', 'model': 'm'}}, 'default_route': 'r1'})
        with self.assertRaisesRegex(ValueError, 'route r1 must be an object'):
            omr.configure({'routes': {'r1': 'string'}, 'default_route': 'r1'})
        with self.assertRaisesRegex(ValueError, 's1d1 weights required'):
            omr.configure({'routes': {'r1': {'url': 'http://a.com/v1', 'protocol': 'chat', 'model': 'm'}}, 'default_route': 'r1', 'decision': {'type': 's1d1', 'high_route': 'r1'}})

if __name__ == '__main__': unittest.main()