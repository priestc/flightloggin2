"""
Posting forms. Guests get extra checks, because an open guest form is what
spam bots look for:

  * a name, which can't be a member's username
  * a hidden "website" field that people never see but bots fill in
  * a signed timestamp: the form must be at least a few seconds old
  * no links at all
  * rate limits per IP address (see views.check_rate_limit)
"""
import time

from django import forms
from django.contrib.auth.models import User
from django.core import signing

from . import bbcode
from .models import Forum

MIN_FORM_SECONDS = 3
MAX_FORM_SECONDS = 24 * 60 * 60
STAMP_SALT = 'forum.form-stamp'


class PostForm(forms.Form):
    body = forms.CharField(widget=forms.Textarea(attrs={'rows': 12, 'id': 'post-body'}),
                           max_length=20000, label='Message')

    # guest-only fields; removed for members in __init__
    guest_name = forms.CharField(max_length=30, min_length=2, label='Your name')
    website = forms.CharField(required=False, label='Leave this empty',
                              widget=forms.TextInput(attrs={'autocomplete': 'off', 'tabindex': '-1'}))
    stamp = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_guest = not (user and user.is_authenticated)
        if self.is_guest:
            if not self.is_bound:
                self.initial['stamp'] = signing.dumps(time.time(), salt=STAMP_SALT)
        else:
            for name in ('guest_name', 'website', 'stamp'):
                del self.fields[name]

    def clean_body(self):
        body = self.cleaned_data['body'].strip()
        if not body:
            raise forms.ValidationError('Please write a message.')
        if self.is_guest and bbcode.has_link(body):
            raise forms.ValidationError('Guests can\'t post links. Log in or register to include one.')
        return body

    def clean_guest_name(self):
        name = self.cleaned_data['guest_name'].strip()
        if User.objects.filter(username__iexact=name).exists():
            raise forms.ValidationError('That name belongs to a member. If it\'s you, please log in.')
        return name

    def clean(self):
        data = super().clean()
        if self.is_guest:
            if data.get('website'):
                raise forms.ValidationError('Your post could not be accepted.')
            try:
                started = signing.loads(data.get('stamp', ''), salt=STAMP_SALT,
                                        max_age=MAX_FORM_SECONDS)
            except signing.BadSignature:
                raise forms.ValidationError('This form has expired. Please copy your message and try again.')
            if time.time() - float(started) < MIN_FORM_SECONDS:
                raise forms.ValidationError('That was quick! Please wait a moment and submit again.')
        return data


class TopicForm(PostForm):
    subject = forms.CharField(max_length=120, label='Subject')
    field_order = ['guest_name', 'subject', 'body', 'website', 'stamp']

    def clean_subject(self):
        subject = self.cleaned_data['subject'].strip()
        if self.is_guest and bbcode.has_link(subject):
            raise forms.ValidationError('Guests can\'t post links.')
        return subject


class EditForm(forms.Form):
    subject = forms.CharField(max_length=120, label='Subject', required=False)
    body = forms.CharField(widget=forms.Textarea(attrs={'rows': 12, 'id': 'post-body'}),
                           max_length=20000, label='Message')

    def __init__(self, *args, edit_subject=False, **kwargs):
        super().__init__(*args, **kwargs)
        if edit_subject:
            self.fields['subject'].required = True
        else:
            del self.fields['subject']


class MoveForm(forms.Form):
    forum = forms.ModelChoiceField(queryset=Forum.objects.select_related('category'),
                                   label='Move to')
