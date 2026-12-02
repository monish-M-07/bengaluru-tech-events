import os
from django import forms
from PIL import Image, UnidentifiedImageError
from .models import Event, UploadedFile, UserProfile


ALLOWED_PROFILE_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
ALLOWED_PILLOW_FORMATS = {'JPEG', 'PNG', 'WEBP', 'GIF'}
MAX_PROFILE_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            'event_name',
            'category',
            'date',
            'time',
            'location',
            'venue',
            'source',
            'organizer',
            'original_source_url',
            'registration_url',
            'description',
        ]
        widgets = {
            'event_name': forms.TextInput(attrs={'placeholder': 'e.g. Bengaluru AI Systems Summit'}),
            'date': forms.DateInput(attrs={'type': 'date'}),
            'time': forms.TimeInput(attrs={'type': 'time'}),
            'location': forms.TextInput(attrs={'placeholder': 'e.g. Koramangala 4th Block, Bengaluru'}),
            'venue': forms.TextInput(attrs={'placeholder': 'e.g. BHIVE Workspace, Indiranagar'}),
            'source': forms.TextInput(attrs={'placeholder': 'e.g. Meetup / GDG Bengaluru'}),
            'organizer': forms.TextInput(attrs={'placeholder': 'e.g. Google Developer Group Bengaluru'}),
            'original_source_url': forms.URLInput(attrs={'placeholder': 'https://...'}),
            'registration_url': forms.URLInput(attrs={'placeholder': 'https://... (external RSVP / tickets)'}),
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Agenda, speakers, and key takeaways...'}),
        }

    def clean_event_name(self):
        name = ' '.join((self.cleaned_data.get('event_name') or '').split()).strip()
        if len(name) < 3:
            raise forms.ValidationError("Event title must be at least 3 characters long.")
        return name

    def clean_location(self):
        loc = ' '.join((self.cleaned_data.get('location') or '').split()).strip()
        if len(loc) < 2:
            raise forms.ValidationError("Location must be at least 2 characters long.")
        return loc

    def clean_source(self):
        src = ' '.join((self.cleaned_data.get('source') or '').split()).strip()
        if len(src) < 2:
            raise forms.ValidationError("Organizer / Source must be at least 2 characters long.")
        return src

    def clean(self):
        cleaned = super().clean()
        event_name = cleaned.get('event_name')
        event_date = cleaned.get('date')
        if event_name and event_date:
            qs = Event.objects.filter(event_name__iexact=event_name, date=event_date)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError(
                    f"Duplicate event detected: '{event_name}' is already scheduled for {event_date}."
                )
        return cleaned


class FileUploadForm(forms.ModelForm):
    class Meta:
        model = UploadedFile
        fields = ['title', 'file', 'description']
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Keynote Slides PDF'}),
            'description': forms.TextInput(attrs={'placeholder': 'Short summary of the document...'}),
        }


def _validate_profile_image_file(image):
    """Shared strict validation for uploaded profile images (extension, Pillow header, <= 5 MB)."""
    if not image or not hasattr(image, 'file'):
        return image

    if getattr(image, 'size', 0) > MAX_PROFILE_IMAGE_BYTES:
        raise forms.ValidationError("Profile image must be 5 MB or smaller.")

    _, ext = os.path.splitext(getattr(image, 'name', '') or '')
    if ext.lower() not in ALLOWED_PROFILE_IMAGE_EXTENSIONS:
        raise forms.ValidationError("Unsupported image format. Please upload JPG, PNG, WEBP, or GIF.")

    try:
        image.seek(0)
        with Image.open(image) as img:
            img_format = (img.format or '').upper()
            img.verify()
        if img_format not in ALLOWED_PILLOW_FORMATS:
            raise forms.ValidationError("Unsupported image encoding. Allowed: JPEG, PNG, WEBP, GIF.")
        image.seek(0)
    except (UnidentifiedImageError, OSError, ValueError):
        raise forms.ValidationError("Invalid or corrupted image file.")

    return image


class ProfileImageForm(forms.ModelForm):
    """Validates uploaded user profile images and optional short bio."""

    class Meta:
        model = UserProfile
        fields = ['profile_image', 'bio']
        widgets = {
            'profile_image': forms.FileInput(
                attrs={'accept': 'image/png,image/jpeg,image/webp,image/gif'}
            ),
            'bio': forms.TextInput(attrs={'placeholder': 'e.g. Backend Engineer & PyData Bengaluru regular'}),
        }

    def clean_profile_image(self):
        return _validate_profile_image_file(self.cleaned_data.get('profile_image'))


class AdminProfileImageUploadForm(forms.ModelForm):
    """Admin image-only upload form so replacing a user's avatar never clears their bio."""

    class Meta:
        model = UserProfile
        fields = ['profile_image']

    def clean_profile_image(self):
        img = self.cleaned_data.get('profile_image')
        if not img:
            raise forms.ValidationError("Please choose an image file to upload.")
        return _validate_profile_image_file(img)
