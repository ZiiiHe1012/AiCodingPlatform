from django import forms
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_disabled_initial(self):
        class Contact(forms.Form):
            name = forms.CharField(initial='A', disabled=True)

        form = Contact({'name': 'B'})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['name'], 'A')
