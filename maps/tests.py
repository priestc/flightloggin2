from django.test import TestCase

class SimpleTest(TestCase):
    def test_kml(self):
        """
        Tests that 1 + 1 always equals 2.
        """
        
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        
        self.assertEqual(1 + 1, 2)


class PlainKmlOptionTest(TestCase):

    def kmz_view(self, request):
        import io
        import zipfile
        from django.http import HttpResponse
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('doc.kml', '<kml>hello</kml>')
            z.writestr('files/red.png', b'png')
        return HttpResponse(buf.getvalue(), content_type='application/vnd.google-earth.kmz')

    def test_format_kml_returns_the_kml_inside(self):
        from django.test import RequestFactory
        from maps.utils import plain_kml_option
        view = plain_kml_option(self.kmz_view)
        response = view(RequestFactory().get('/kml/x.kmz', {'format': 'kml'}))
        self.assertEqual(response.content, b'<kml>hello</kml>')
        self.assertTrue(response['Content-Type'].startswith('application/vnd.google-earth.kml+xml'))

    def test_kmz_by_default(self):
        from django.test import RequestFactory
        from maps.utils import plain_kml_option
        response = plain_kml_option(self.kmz_view)(RequestFactory().get('/kml/x.kmz'))
        self.assertEqual(response['Content-Type'], 'application/vnd.google-earth.kmz')
