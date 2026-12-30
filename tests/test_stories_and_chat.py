from unittest.mock import patch

import requests

from story.models import Story
from .base import SiteTest


class StoryTests(SiteTest):
    def test_story_flow(self):
        self.post('/stories/add/', {'title': 'Дом', 'content': '<script>alert(1)</script>'}, self.user)
        row = Story.objects.get()
        url = f'/stories/{row.pk}/'
        self.assertNotContains(self.client.get(url), '<script>alert(1)')
        self.post(url, {'text': 'Ура'}, self.other)
        self.post(url, {'text': '   '}, status=200)
        self.post(url + 'like/')
        self.assertEqual((row.comments.count(), row.likes.count()), (1, 1))
        self.assertEqual(self.client.get(url + 'edit/').status_code, 404)
        self.post(url + 'moderate/', status=403)
        self.post(url + 'moderate/', user=self.admin)
        self.assertEqual(self.as_user(self.other).get(url).status_code, 404)
        self.assertEqual(self.as_user(self.user).get(url).status_code, 200)
        self.assertNotContains(self.client.get('/stories/'), url)
        self.assertContains(self.client.get('/stories/my/'), url)


class ChatTests(SiteTest):
    def test_reply_is_kept_for_this_visitor(self):
        with patch.dict('os.environ', GROQ_API_KEY='key'), patch('ai_assistant.assistant.requests.post') as call:
            call.return_value.json.return_value = {'choices': [{'message': {'content': 'Покажите врачу'}}]}
            self.post('/chat/', {'message': 'Кот чихает'})
        self.assertIn('Бруно', call.call_args.kwargs['json']['messages'][0]['content'])
        self.assertContains(self.client.get('/chat/'), 'Покажите врачу')
        self.assertNotContains(self.client_class().get('/chat/'), 'Покажите врачу')
        self.post('/chat/clear/')
        self.assertNotContains(self.client.get('/chat/'), 'Покажите врачу')

    def test_failures_show_a_friendly_message(self):
        for key, error in (('', None), ('key', requests.Timeout('secret detail'))):
            with patch.dict('os.environ', GROQ_API_KEY=key), patch('ai_assistant.assistant.requests.post', side_effect=error), \
                    self.assertLogs('ai_assistant.views', 'WARNING'):
                self.post('/chat/', {'message': 'Привет'})
            page = self.client.get('/chat/')
            self.assertContains(page, 'Помощник временно недоступен')
            self.assertNotContains(page, 'secret detail')
