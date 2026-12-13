from django import forms
from django.core.validators import FileExtensionValidator


class RestoreDatabaseForm(forms.Form):
    respaldo = forms.FileField(
        label='Archivo de respaldo SQLite',
        validators=[FileExtensionValidator(allowed_extensions=['sqlite3', 'db'])],
        widget=forms.ClearableFileInput(attrs={'accept': '.sqlite3,.db'}),
    )
    confirmar = forms.BooleanField(
        label='Entiendo que esta acción reemplazará la base de datos actual.',
        required=True,
    )

    def clean_respaldo(self):
        archivo = self.cleaned_data['respaldo']
        maximo_bytes = 512 * 1024 * 1024
        if archivo.size > maximo_bytes:
            raise forms.ValidationError('El archivo no puede superar los 512 MB.')
        return archivo
