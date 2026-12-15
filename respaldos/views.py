import os
import re
import sqlite3
import tempfile
import uuid
from contextlib import closing
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.files import File
from django.db import DatabaseError, connections
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.text import get_valid_filename

from manejo_errores.middleware import preserve_error_response
from usuarios.decorators import administrador_requerido
from usuarios.models import Perfil, Rol
from .models import Respaldos
from .forms import RestoreDatabaseForm


BACKUP_DIRECTORY = 'respaldos'
BACKUP_FILENAME = re.compile(
    r'^database-backup-\d{8}-\d{6}-[a-f0-9]{8}\.sqlite3$'
)
BACKUP_STORAGE = Respaldos._meta.get_field('respaldo').storage


def _backup_profile(request):
    perfil = Perfil.objects.filter(user=request.user).first()
    if perfil is None:
        messages.error(
            request,
            'No se encontró un perfil para registrar esta operación.',
        )
    return perfil


def _sqlite_database_path():
    database = settings.DATABASES['default']
    if database['ENGINE'] != 'django.db.backends.sqlite3':
        raise ValueError('Los respaldos completos disponibles requieren SQLite.')

    database_path = Path(database['NAME'])
    if not database_path.is_file():
        raise ValueError('No se encontró el archivo de la base de datos.')
    return database_path


def _create_database_snapshot():
    database_path = _sqlite_database_path()
    file_descriptor, snapshot_name = tempfile.mkstemp(
        prefix='database-backup-',
        suffix='.sqlite3',
        dir=database_path.parent,
    )
    os.close(file_descriptor)
    snapshot_path = Path(snapshot_name)

    try:
        connection = connections['default']
        connection.ensure_connection()
        with closing(sqlite3.connect(str(snapshot_path))) as destination:
            connection.connection.backup(destination)
        return snapshot_path
    except (OSError, sqlite3.Error):
        snapshot_path.unlink(missing_ok=True)
        raise


def _store_snapshot(snapshot_path, perfil):
    timestamp = timezone.localtime().strftime('%Y%m%d-%H%M%S')
    filename = f'database-backup-{timestamp}-{uuid.uuid4().hex[:8]}.sqlite3'
    respaldo = Respaldos(nombre=filename, usuario=perfil)
    with snapshot_path.open('rb') as source:
        respaldo.respaldo.save(filename, File(source), save=False)
    try:
        respaldo.save()
    except DatabaseError:
        respaldo.respaldo.delete(save=False)
        raise
    return respaldo


def _record_snapshot(storage_path, perfil):
    return Respaldos.objects.get_or_create(
        respaldo=storage_path,
        defaults={
            'nombre': Path(storage_path).name,
            'usuario': perfil,
        },
    )[0]


def _list_snapshots():
    try:
        _, filenames = BACKUP_STORAGE.listdir(BACKUP_DIRECTORY)
    except FileNotFoundError:
        return []

    snapshots = []
    for filename in filenames:
        if not BACKUP_FILENAME.fullmatch(filename):
            continue
        storage_path = f'{BACKUP_DIRECTORY}/{filename}'
        snapshots.append({
            'filename': filename,
            'storage_path': storage_path,
            'size': BACKUP_STORAGE.size(storage_path),
            'modified': BACKUP_STORAGE.get_modified_time(storage_path),
        })
    return sorted(snapshots, key=lambda item: item['modified'], reverse=True)


def _validate_uploaded_database(snapshot_path, user_id):
    with snapshot_path.open('rb') as source:
        if source.read(16) != b'SQLite format 3\x00':
            raise ValueError('El archivo seleccionado no es una base SQLite válida.')

    try:
        with closing(sqlite3.connect(str(snapshot_path))) as candidate:
            integrity = candidate.execute('PRAGMA quick_check').fetchone()
            if not integrity or integrity[0] != 'ok':
                raise ValueError('La base de datos tiene errores de integridad.')

            source_tables = {
                row[0] for row in candidate.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            required_tables = set(connections['default'].introspection.table_names())
            if not required_tables.issubset(source_tables):
                raise ValueError(
                    'El respaldo no contiene todas las tablas de esta aplicación.'
                )

            source_migrations = set(candidate.execute(
                'SELECT app, name FROM django_migrations'
            ).fetchall())
            with connections['default'].cursor() as cursor:
                cursor.execute('SELECT app, name FROM django_migrations')
                current_migrations = set(cursor.fetchall())
            if source_migrations != current_migrations:
                raise ValueError(
                    'El respaldo fue creado con una versión de esquema distinta.'
                )

            perfil_table = Perfil._meta.db_table
            rol_table = Rol._meta.db_table
            perfil_user_column = Perfil._meta.get_field('user').column
            perfil_rol_column = Perfil._meta.get_field('rol').column
            rol_pk_column = Rol._meta.pk.column
            rol_nombre_column = Rol._meta.get_field('nombre').column
            sql = (
                f'SELECT 1 FROM "{perfil_table}" p '
                f'JOIN "{rol_table}" r ON p."{perfil_rol_column}" = r."{rol_pk_column}" '
                f'WHERE p."{perfil_user_column}" = ? AND r."{rol_nombre_column}" = ?'
            )
            if candidate.execute(sql, [user_id, 'Administrador']).fetchone() is None:
                raise ValueError(
                    'El respaldo no conserva el perfil administrador que inició la restauración.'
                )
    except sqlite3.Error as error:
        raise ValueError('No se pudo leer el archivo SQLite seleccionado.') from error


def _replace_database(snapshot_path):
    database_path = _sqlite_database_path()
    previous_path = database_path.with_name(
        f'.{database_path.name}.{uuid.uuid4().hex}.previous'
    )

    connections.close_all()
    for suffix in ('-wal', '-shm'):
        sidecar = Path(f'{database_path}{suffix}')
        if sidecar.exists():
            sidecar.unlink()

    os.replace(database_path, previous_path)
    try:
        os.replace(snapshot_path, database_path)
    except OSError:
        os.replace(previous_path, database_path)
        raise

    try:
        previous_path.unlink()
    except OSError:
        return False
    return True


def _render_backups(request, form=None, status=200):
    respaldos = Paginator(_list_snapshots(), 10).get_page(
        request.GET.get('page')
    )
    return render(
        request,
        'respaldos/respaldo_list.html',
        {
            'respaldos': respaldos,
            'page_obj': respaldos,
            'restore_form': form or RestoreDatabaseForm(),
        },
        status=status,
    )


@login_required
@administrador_requerido(redirect_to='inicio')
def lista_respaldos(request):
    return _render_backups(request)


@login_required
@administrador_requerido(redirect_to='inicio')
def crear_respaldo(request):
    if request.method != 'POST':
        return redirect('lista_respaldos')

    perfil = _backup_profile(request)
    if perfil is None:
        return redirect('inicio')

    snapshot_path = None
    try:
        snapshot_path = _create_database_snapshot()
        _store_snapshot(snapshot_path, perfil)
    except (OSError, sqlite3.Error, ValueError) as error:
        messages.error(request, f'No se pudo crear el respaldo: {error}')
    except DatabaseError as error:
        messages.error(request, f'No se pudo registrar el respaldo: {error}')
    else:
        messages.success(request, 'El respaldo SQLite se creó correctamente.')
    finally:
        if snapshot_path and snapshot_path.exists():
            snapshot_path.unlink()

    return redirect('lista_respaldos')


@login_required
@administrador_requerido(redirect_to='inicio')
def descargar_respaldo(request, filename):
    if not BACKUP_FILENAME.fullmatch(filename):
        raise Http404

    storage_path = f'{BACKUP_DIRECTORY}/{filename}'
    if not BACKUP_STORAGE.exists(storage_path):
        raise Http404
    return FileResponse(
        BACKUP_STORAGE.open(storage_path, 'rb'),
        as_attachment=True,
        filename=get_valid_filename(filename),
    )


@login_required
@administrador_requerido(redirect_to='inicio')
def restaurar_respaldo(request):
    if request.method != 'POST':
        return redirect('lista_respaldos')

    perfil = _backup_profile(request)
    if perfil is None:
        return redirect('inicio')

    form = RestoreDatabaseForm(request.POST, request.FILES)
    if not form.is_valid():
        return preserve_error_response(_render_backups(request, form, status=400))

    database_path = None
    uploaded_path = None
    safety_path = None
    try:
        database_path = _sqlite_database_path()
        file_descriptor, uploaded_name = tempfile.mkstemp(
            prefix='database-restore-',
            suffix='.sqlite3',
            dir=database_path.parent,
        )
        os.close(file_descriptor)
        uploaded_path = Path(uploaded_name)

        with uploaded_path.open('wb') as destination:
            for chunk in form.cleaned_data['respaldo'].chunks():
                destination.write(chunk)

        _validate_uploaded_database(uploaded_path, request.user.pk)
        safety_path = _create_database_snapshot()
        safety_backup = _store_snapshot(safety_path, perfil)
        safety_name = safety_backup.respaldo.name
        replaced_cleanly = _replace_database(uploaded_path)
        try:
            _record_snapshot(safety_name, perfil)
        except DatabaseError:
            messages.warning(
                request,
                f'El respaldo se restauró y la copia anterior quedó guardada como '
                f'{Path(safety_name).name}, pero no se pudo registrar en el historial.',
            )
            return redirect('lista_respaldos')

        if replaced_cleanly:
            messages.success(
                request,
                f'Respaldo restaurado. La base anterior se guardó como {Path(safety_name).name}.',
            )
        else:
            messages.warning(
                request,
                f'El respaldo se restauró, pero no se pudo eliminar una copia temporal previa. '
                f'La base anterior está guardada como {Path(safety_name).name}.',
            )
    except (DatabaseError, OSError, sqlite3.Error, ValueError) as error:
        messages.error(request, f'No se pudo restaurar el respaldo: {error}')
    finally:
        for temporary_path in (uploaded_path, safety_path):
            if temporary_path and temporary_path.exists():
                temporary_path.unlink()

    return redirect('lista_respaldos')
