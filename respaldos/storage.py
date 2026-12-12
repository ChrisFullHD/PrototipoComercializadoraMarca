from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.urls import reverse
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateBackupStorage(FileSystemStorage):
    def __init__(self, location=None, base_url='/_private_backups/'):
        if location is None:
            location = settings.BASE_DIR / 'private_backups'
        super().__init__(location=location, base_url=base_url)

    def url(self, name):
        return reverse(
            'descargar_respaldo',
            kwargs={'filename': name.rsplit('/', 1)[-1]},
        )
