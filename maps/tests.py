from django.test import TestCase

class SimpleTest(TestCase):
    def test_kml(self):
        """
        Tests that 1 + 1 always equals 2.
        """
        
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        
        self.assertEqual(1 + 1, 2)
