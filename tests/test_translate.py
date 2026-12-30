from django.test import SimpleTestCase

from core.translate import translate_page


class TranslateTests(SimpleTestCase):
    def check(self, source, expected):
        self.assertEqual(translate_page(source, 'en'), expected)

    def test_phrases(self):
        self.check('<h1>Животные</h1>', '<h1>Animals</h1>')
        self.check('<a>← Назад</a>', '<a>← Back</a>')
        self.check('<li>Телефон: <b>5</b></li>', '<li>Phone: <b>5</b></li>')
        self.check('<input placeholder="Телефон">', '<input placeholder="Phone">')

    def test_user_text_stays(self):
        for source in ('<p>Мой пёс любит гулять</p>', '<textarea>Телефон</textarea>', '<input value="Телефон">',
                       '<p>&lt;script&gt;Привет</p>', '<script>const a = "Телефон"</script>'):
            self.check(source, source)
