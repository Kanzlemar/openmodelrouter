import unittest
import omr

class TestConfigErrors(unittest.TestCase):
    def test_config_errors(self):
        cases = [
            ({}, 'missing routes'),
            ({'routes': {}}, 'invalid routes'),
            ({'routes': {'r1': {}}, 'default_route': 'r1'}, 'missing protocol in r1'),
            ({'routes': {'r1': 'str'}, 'default_route': 'r1'}, 'route r1 must be an object'),
            ({'routes': {'r1': {'protocol': 'chat'}}, 'default_route': 'r1'}, 'invalid model'),
            ({'routes': {'r1': {'protocol': 'chat', 'model': 'm'}}, 'default_route': 'r1', 'decision': {'type': 'command'}}, 'invalid command'),
        ]
        for cfg, msg in cases:
            with self.subTest(msg=msg):
                with self.assertRaisesRegex(ValueError, msg):
                    omr.configure(cfg)

if __name__ == '__main__': unittest.main()