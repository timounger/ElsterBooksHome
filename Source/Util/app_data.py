"""!
********************************************************************************
@file   app_data.py
@brief  Application paths, resources, persistent settings and system helper functions
********************************************************************************
"""

# autopep8: off
import sys
import os
import io
import logging
import enum
from collections.abc import Callable
from typing import Any, TYPE_CHECKING
import socket
import platform
import subprocess
from subprocess import CompletedProcess
import traceback
import importlib.util
import inspect

from packaging.version import Version

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    import win32crypt  # pylint: disable=import-error
else:
    win32crypt = None

from PyQt6.QtCore import QSettings, QByteArray  # pylint: disable=wrong-import-position
from PyQt6.QtGui import QActionGroup, QAction  # pylint: disable=wrong-import-position

from Source.version import APP_NAME, __author__, is_running_as_exe, BUILD_NUITKA  # pylint: disable=wrong-import-position
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow
# autopep8: on

# Fix for PyInstaller + mt940 (stdout may be None)
if sys.stdout is None:
    sys.stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
if sys.stderr is None:
    sys.stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")

log = logging.getLogger(__name__)

if is_running_as_exe():
    if BUILD_NUITKA:
        _EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    else:
        _EXE_DIR = "."
    GIT_REPO_PATH = _EXE_DIR
    DATA_PATH = "Data"
    TOOLS_FOLDER = "Tools"
    EXPORT_PATH = "Export"
    PLUGINS_PATH = "plugins"
else:
    GIT_REPO_PATH = "../"
    DATA_PATH = "../Data"
    TOOLS_FOLDER = "../Resources/Tools"
    EXPORT_PATH = "../Export"
    PLUGINS_PATH = "plugins"


def resource_path(relative_path: str) -> str:
    """!
    @brief Get the absolute path to a resource given by a relative path depending on the environment (EXE or Python).
    @param relative_path : the relative path to a file or directory.
    @return absolute path to the resource.
    """
    if BUILD_NUITKA:
        base_path = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    else:
        base_path = getattr(sys, "_MEIPASS", os.path.abspath("../"))
    full_path = os.path.join(base_path, relative_path)
    log.debug("Resource Path (relative %s): %s", relative_path, full_path)
    return full_path


def thread_dialog(dialog: Any) -> None:
    """!
    @brief Execute dialog with exception handling to display errors via the main thread.
    @param dialog : thread dialog object with show_dialog() and ui attributes.
    """
    try:
        dialog.show_dialog()
    except Exception:
        exc_type, exc_value, exc_tb = sys.exc_info()
        err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))  # complete stacktrace
        log.error(err_msg)
        dialog.ui.qt_exception_hook.exception_caught.emit(err_msg)


def run_subprocess(command: list[str], encoding: str | None = None) -> CompletedProcess[str]:
    """!
    @brief Run subprocess without opening a terminal window.
    @param command : command line arguments list for subprocess.run.
    @param encoding : encoding of the output. None for the system encoding.
    @return CompletedProcess with captured stdout and stderr.
    """
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    result = subprocess.run(command, capture_output=True, text=True, encoding=encoding, errors="replace", check=True, startupinfo=startupinfo)
    return result


def open_subprocess(command: list[str], working_dir: str | None = None) -> None:
    """!
    @brief Open a GUI subprocess non-blocking.
    @param command : command line arguments list for subprocess.Popen.
    @param working_dir : working directory of the subprocess. None for the current directory.
    """
    subprocess.Popen(command, text=True, cwd=working_dir)  # pylint: disable=consider-using-with


def get_computer_name() -> str:
    """!
    @brief Return the local machine's hostname, or empty string on failure.
    @return hostname of the local machine, or empty string on failure.
    """
    try:
        hostname = socket.gethostname()
    except Exception:
        hostname = ""
    return hostname


def open_explorer(explorer_path: str, open_folder: bool = False) -> None:
    """!
    @brief Open Windows Explorer at the given path.
    @param explorer_path : file or folder path to reveal in Windows Explorer.
    @param open_folder : True to open the folder directly, False to open explorer with the item selected.
    """
    win_path = explorer_path.replace("/", "\\")
    command = f'explorer "{win_path}"' if open_folder else f'explorer /select,"{win_path}"'  # quotes for names with comma
    with subprocess.Popen(command):
        pass


def create_action_group(parent: "MainWindow", actions: list[QAction], current_value: Any, match_values: list[Any]) -> QActionGroup:
    """!
    @brief Create an exclusive action group and check the matching action.
    @param parent : parent window controller.
    @param actions : list of QAction objects to add.
    @param current_value : current setting value.
    @param match_values : list of possible values to match against the current setting.
    @return exclusive action group object.
    """
    action_group = QActionGroup(parent)
    for action in actions:
        action_group.addAction(action)
    for i, match_value in enumerate(match_values):
        if match_value == current_value:
            actions[i].setChecked(True)
            break
    return action_group


def try_load_plugin(name: str, path: str) -> Any:
    """!
    @brief Try to load a Python plugin module from a file path.
    @param name : plugin module name.
    @param path : file path to the plugin module.
    @return loaded module or None on failure.
    """
    if not os.path.isfile(path):
        return None
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    except Exception as e:
        log.error("Plugin '%s' could not be loaded: %s", name, e)
    return None


def load_plugins(plugin_dir: str | None = None) -> list[Any]:
    """!
    @brief Load all plugin modules from a directory.
    @param plugin_dir : plugin directory path (default: PLUGINS_PATH).
    @return list of loaded plugin modules.
    """
    if plugin_dir is None:
        plugin_dir = PLUGINS_PATH
    plugins: list[Any] = []
    if not os.path.isdir(plugin_dir):
        return plugins
    for file_name in sorted(os.listdir(plugin_dir)):
        if file_name.endswith(".py") and not file_name.startswith("_"):
            path = os.path.join(plugin_dir, file_name)
            name = file_name[:-3]
            module = try_load_plugin(name, path)
            if module is not None:
                plugins.append(module)
    return plugins


def function_accepts_params(func: Callable[..., object], *args: object) -> bool:
    """!
    @brief Check if a function signature accepts the given arguments.
    @param func : callable to check.
    @param args : arguments to validate against function signature.
    @return True if function accepts the arguments, False otherwise.
    """
    sig = inspect.signature(func)
    try:
        sig.bind(*args)
        return True
    except TypeError:
        return False


# Files and Paths
# https://icons8.com/icons/fluency-systems-regular
# https://www.flaticon.com/free-icon/list-search_7560656
# https://compresspng.com/
# https://ezgif.com/optimize
# https://compress-image.net/compress-image-online/compress-ico
# https://www.zamzar.com/compress-bmp/
# https://invert.imageonline.co/de/
# General Icon and Images
ICON_APP_PATH = "Resources/app.ico"
ICON_APP_FAVICON_PATH = "Resources/favicon.ico"
ICON_APP = resource_path(ICON_APP_PATH)
IMG_SPLASH = resource_path("Resources/splash.gif")
LOGO_ZUGFERD = resource_path("Resources/InvoiceImage/zugferd.png")
LOGO_ZUGFERD_SVG = resource_path("Resources/InvoiceImage/zugferd.svg")
IMG_DROP_FILE = resource_path("Resources/Icon/drop_file.png")
# Menu Settings
ICON_THEME_LIGHT = resource_path("Resources/Icon/theme_light.png")
ICON_THEME_DARK = resource_path("Resources/Icon/theme_dark.png")
# Menu Help
ICON_HELP_LIGHT = resource_path("Resources/Icon/help_light.png")
ICON_HELP_DARK = resource_path("Resources/Icon/help_dark.png")
ICON_GITHUB_LIGHT = resource_path("Resources/Icon/github_light.png")
ICON_GITHUB_DARK = resource_path("Resources/Icon/github_dark.png")
HELP_PATH = resource_path("Resources/Help/")
# other (none menu)
ICON_CONTACT_LIGHT = resource_path("Resources/Icon/contact_light.png")
ICON_CONTACT_DARK = resource_path("Resources/Icon/contact_dark.png")

ICON_ATTACH_LIGHT = resource_path("Resources/Icon/file_attach_light.png")
ICON_ATTACH_DARK = resource_path("Resources/Icon/file_attach_dark.png")
ICON_PDF_LIGHT = resource_path("Resources/Icon/file_pdf_light.png")
ICON_PDF_DARK = resource_path("Resources/Icon/file_pdf_dark.png")
ICON_WORD_LIGHT = resource_path("Resources/Icon/file_word_light.png")
ICON_WORD_DARK = resource_path("Resources/Icon/file_word_dark.png")
ICON_EXCEL_LIGHT = resource_path("Resources/Icon/file_excel_light.png")
ICON_EXCEL_DARK = resource_path("Resources/Icon/file_excel_dark.png")
ICON_XML_LIGHT = resource_path("Resources/Icon/file_xml_light.png")
ICON_XML_DARK = resource_path("Resources/Icon/file_xml_dark.png")
ICON_ZUGFERD_LIGHT = resource_path("Resources/Icon/file_zugferd_light.png")
ICON_ZUGFERD_DARK = resource_path("Resources/Icon/file_zugferd_dark.png")

ICON_SEARCH_LIST_LIGHT = resource_path("Resources/Icon/search_list_light.png")
ICON_SEARCH_LIST_DARK = resource_path("Resources/Icon/search_list_dark.png")

ICON_CIRCLE_WHITE = resource_path("Resources/Icon/circle_white.png")
ICON_CIRCLE_GREEN = resource_path("Resources/Icon/circle_green.png")
ICON_CIRCLE_ORANGE = resource_path("Resources/Icon/circle_orange.png")
ICON_CIRCLE_RED = resource_path("Resources/Icon/circle_red.png")

ICON_DELETE_LIGHT = resource_path("Resources/Icon/delete_file_light.png")
ICON_DELETE_DARK = resource_path("Resources/Icon/delete_file_dark.png")
ICON_INVOICE_LIGHT = resource_path("Resources/Icon/create_invoice_light.png")
ICON_INVOICE_DARK = resource_path("Resources/Icon/create_invoice_dark.png")
ICON_CONFIG_LIGHT = resource_path("Resources/Icon/config_light.png")
ICON_CONFIG_DARK = resource_path("Resources/Icon/config_dark.png")
ICON_OPEN_FOLDER_LIGHT = resource_path("Resources/Icon/open_folder_light.png")
ICON_OPEN_FOLDER_DARK = resource_path("Resources/Icon/open_folder_dark.png")

ICON_GIT_COMMIT = resource_path("Resources/Icon/git_commit.png")
ICON_GIT_PULL = resource_path("Resources/Icon/git_pull.png")
ICON_GIT_PUSH = resource_path("Resources/Icon/git_push.png")
ICON_CREATE_REPO = resource_path("Resources/Icon/create_repo.png")

ICON_ARROW_LEFT_LIGHT = resource_path("Resources/Icon/arrow_left_light.png")
ICON_ARROW_LEFT_DARK = resource_path("Resources/Icon/arrow_left_dark.png")
ICON_ARROW_RIGHT_LIGHT = resource_path("Resources/Icon/arrow_right_light.png")
ICON_ARROW_RIGHT_DARK = resource_path("Resources/Icon/arrow_right_dark.png")
ICON_ARROW_UP_LIGHT = resource_path("Resources/Icon/arrow_up_light.png")
ICON_ARROW_UP_DARK = resource_path("Resources/Icon/arrow_up_dark.png")
ICON_ARROW_DOWN_LIGHT = resource_path("Resources/Icon/arrow_down_light.png")
ICON_ARROW_DOWN_DARK = resource_path("Resources/Icon/arrow_down_dark.png")

ICON_UPDATE_LIGHT = resource_path("Resources/Icon/update_light.svg")
ICON_UPDATE_DARK = resource_path("Resources/Icon/update_dark.svg")
ICON_TICK_GREEN = resource_path("Resources/Icon/tick_green.png")
ICON_CROSS_RED = resource_path("Resources/Icon/cross_red.png")
ICON_LICENSE_LIGHT = resource_path("Resources/Icon/license_light.png")
ICON_LICENSE_DARK = resource_path("Resources/Icon/license_dark.png")

ICON_WARNING = resource_path("Resources/Icon/warning.png")

ICON_OLLAMA_LIGHT = resource_path("Resources/Icon/ollama_light.png")
ICON_OLLAMA_DARK = resource_path("Resources/Icon/ollama_dark.png")
ICON_OPEN_AI_LIGHT = resource_path("Resources/Icon/openai_light.png")
ICON_OPEN_AI_DARK = resource_path("Resources/Icon/openai_dark.png")
ICON_GEMINI = resource_path("Resources/Icon/gemini.png")
ICON_MISTRAL = resource_path("Resources/Icon/mistral.png")
ICON_GROQ = resource_path("Resources/Icon/groq.png")

# License
LICENSE_FILE = resource_path("LICENSE.md")

# schemata
SCHEMATA_PATH = resource_path("Resources/schemata/")

# Git
GIT_IGNORE_FILE = resource_path("Resources/Git/template.gitignore")

# Fonts
# https://github.com/liberationfonts/liberation-fonts/files/7261482/liberation-fonts-ttf-2.1.5.tar.gz
FONT_LIBERATION_MONO_BOLD = resource_path("Resources/Fonts/LiberationMono-Bold.ttf")
FONT_LIBERATION_MONO_BOLD_ITALIC = resource_path("Resources/Fonts/LiberationMono-BoldItalic.ttf")
FONT_LIBERATION_MONO_ITALIC = resource_path("Resources/Fonts/LiberationMono-Italic.ttf")
FONT_LIBERATION_MONO_REGULAR = resource_path("Resources/Fonts/LiberationMono-Regular.ttf")
FONT_LIBERATION_SANS_BOLD = resource_path("Resources/Fonts/LiberationSans-Bold.ttf")
FONT_LIBERATION_SANS_BOLD_ITALIC = resource_path("Resources/Fonts/LiberationSans-BoldItalic.ttf")
FONT_LIBERATION_SANS_ITALIC = resource_path("Resources/Fonts/LiberationSans-Italic.ttf")
FONT_LIBERATION_SANS_REGULAR = resource_path("Resources/Fonts/LiberationSans-Regular.ttf")
FONT_LIBERATION_SERIF_BOLD = resource_path("Resources/Fonts/LiberationSerif-Bold.ttf")
FONT_LIBERATION_SERIF_BOLD_ITALIC = resource_path("Resources/Fonts/LiberationSerif-BoldItalic.ttf")
FONT_LIBERATION_SERIF_ITALIC = resource_path("Resources/Fonts/LiberationSerif-Italic.ttf")
FONT_LIBERATION_SERIF_REGULAR = resource_path("Resources/Fonts/LiberationSerif-Regular.ttf")

# FinTS
# https://python-fints.readthedocs.io/en/latest/quickstart.html#register-for-a-product-id
FINTS_INSTITUTE_FILE = resource_path("Resources/FinTS/fints_institute NEU mit BIC Master.csv")

# Settings Registry
ORGANIZATION_NAME = __author__
APPLICATION_NAME = APP_NAME
SETTINGS_HANDLE = QSettings(ORGANIZATION_NAME, APPLICATION_NAME)


class ETab(int, enum.Enum):
    """!
    @brief Selected Tab in main window.
    """
    DASHBOARD = 0
    CONTACTS = 1
    INCOME = 2
    EXPENDITURE = 3
    DOCUMENT = 4
    EXPORT = 5
    SETTINGS = 6


class EDocView(enum.IntEnum):
    """!
    @brief Index of document view.
    """
    PDF = 0
    XML = 1


class ETheme(str, enum.Enum):
    """!
    @brief Available application themes.
    """
    LIGHT = "light"
    DARK = "dark"
    CLASSIC = "classic"
    SYSTEM = "system"


class EInvoiceOption(str, enum.Enum):
    """!
    @brief Available invoice output format options.
    """
    EXCEL = "Excel erstellen"
    PDF = "PDF erstellen"
    XML = "XRechnung erstellen"
    ZUGFERD = "ZUGFeRD erstellen"


class EAiType(str, enum.Enum):
    """!
    @brief Available AI provider types.
    """
    DEACTIVATED = "Deactivated"
    OPEN_AI = "OpenAI"
    GEMINI = "Gemini"
    MISTRAL = "Mistral"
    GROQ = "Groq"
    OLLAMA = "Ollama"


# sections
SECTION_SETTINGS = "SETTINGS"
SECTION_TABLE_COLUMN = "TABLE_COLUMN"
SECTION_AI = "AI"
SECTION_FINTS = "FINTS"

# keys and default values
KEY_TAB = "last_tab"
DEFAULT_TAB = ETab.DASHBOARD.value
KEY_DOC_VIEW = "last_doc_view"
DEFAULT_DOC_VIEW = EDocView.PDF
KEY_THEME = "darkmode"
DEFAULT_THEME = ETheme.SYSTEM
KEY_VERBOSITY = "verbosity"
DEFAULT_LOG_LEVEL = logging.WARNING
KEY_LAST_DIR_PATH = "last_dir"
DEFAULT_LAST_DIR_PATH = "./"
KEY_DISMISSED_VERSION = "update_version"
DEFAULT_DISMISSED_VERSION = "0.0.0"
KEY_INVOICE_OPTION = "invoice_option"
DEFAULT_INVOICE_OPTION = EInvoiceOption.ZUGFERD
KEY_QR_CODE = "qr_code"
KEY_RECORD_INCOME = "record_income"
DEFAULT_QR_CODE = False
DEFAULT_RECORD_INCOME = False
KEY_BEVERAGE_MODE = "beverage_mode"
DEFAULT_BEVERAGE_MODE = False

KEY_CONTACTS_COLUMN = "contacts"
KEY_DOCUMENT_COLUMN = "document"
KEY_INCOME_COLUMN = "income"
KEY_EXPENDITURE_COLUMN = "expenditure"
DEFAULT_COLUMN: dict[str, Any] = {}

KEY_AI_TYPE = "ai_type"
DEFAULT_AI_TYPE = EAiType.DEACTIVATED
NO_STORED_MODEL = ""  # the default model of the AI is used
KEY_OLLAMA_MODEL = "ollama_model"
KEY_GPT_MODEL = "gpt_model"
KEY_GEMINI_MODEL = "gemini_model"
KEY_MISTRAL_MODEL = "mistral_model"
KEY_GROQ_MODEL = "groq_model"
KEY_GPT_API_KEY = "api_key"
DEFAULT_GPT_API_KEY = ""
KEY_GEMINI_API_KEY = "gemini_api_key"
DEFAULT_GEMINI_API_KEY = ""
KEY_MISTRAL_API_KEY = "mistral_api_key"
DEFAULT_MISTRAL_API_KEY = ""
KEY_GROQ_API_KEY = "groq_api_key"
DEFAULT_GROQ_API_KEY = ""

KEY_BLZ = "blz"
DEFAULT_BLZ = ""
KEY_URL = "alias"
DEFAULT_URL = ""
KEY_USER_ID = "user_id"
DEFAULT_USER_ID = ""
KEY_PIN = "pin"
DEFAULT_PIN = ""
KEY_IBAN = "iban"
DEFAULT_IBAN = ""
KEY_TAN_MECHANISM = "tan_mechanism"
DEFAULT_TAN_MECHANISM = ""


KEY_GEOMETRY = "window_geometry"
KEY_STATE = "window_state"
DEFAULT_WIN_WIDTH = 720
DEFAULT_WIN_HEIGHT = 450


def get_settings_handle() -> QSettings:
    """!
    @brief Get the settings handle.
    @return global QSettings instance for reading and writing persistent configuration.
    """
    return SETTINGS_HANDLE


def get_registry_value(handle: QSettings, key: str, is_value_required: bool = True) -> Any:
    """!
    @brief Read the registry value with given handle and key.
    @param handle : QSettings/SETTINGS instance positioned within a group.
    @param key : registry key to look up.
    @param is_value_required : [True] raise error if setting is None; [False] allow None as valid setting.
    @return value that is mapped to the given key or raises a KeyError if key not found in handle.
    """
    value = handle.value(key, defaultValue=None)
    if is_value_required and value is None:
        raise KeyError(f"{key} not found in group {handle.group()}")
    return value


def _encrypt_string(value: str) -> str | bytes:
    """!
    @brief Encrypt a string using Windows DPAPI, or return it unchanged on other platforms.
    @param value : plaintext string to encrypt.
    @return encrypted bytes on Windows, or the original string on other platforms.
    """
    if IS_WINDOWS and len(value) > 0:
        result: bytes = win32crypt.CryptProtectData(bytes(value, "utf-8"))  # pylint: disable=possibly-used-before-assignment
        return result
    return value


def _decrypt_string(encrypted_value: str | bytes) -> str:
    """!
    @brief Decrypt a DPAPI-encrypted value, or return it unchanged on other platforms.
    @param encrypted_value : encrypted bytes on Windows, or plaintext string on other platforms.
    @return decrypted plaintext string.
    """
    if IS_WINDOWS and len(encrypted_value) > 0:
        _, decrypted_bytes = win32crypt.CryptUnprotectData(encrypted_value)
        result: str = decrypted_bytes.decode("utf-8")
        return result
    return encrypted_value if isinstance(encrypted_value, str) else ""


def clear_settings() -> None:
    """!
    @brief Delete the general, table column and AI settings (including the API keys), so that the default values are used.
           The FinTS access data is kept.
    """
    log.warning("Set default configuration settings")
    handle = get_settings_handle()
    # the access data of FinTS is kept
    for group in [SECTION_SETTINGS, SECTION_TABLE_COLUMN, SECTION_AI]:
        handle.beginGroup(group)
        handle.remove("")  # delete group
        handle.endGroup()


def write_last_tab(tab_idx: int) -> None:
    """!
    @brief Write the last tab to persistent storage.
    @param tab_idx : tab index.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_TAB, tab_idx)
    handle.endGroup()


def read_last_tab() -> int:
    """!
    @brief Read the last tab from persistent storage.
    @return last selected tab index.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        tab_idx = int(get_registry_value(handle, KEY_TAB))
        ETab(tab_idx)  # try if valid tab index
    except Exception as e:
        log.debug("Last Tab not found, using default values (%s)", str(e))
        tab_idx = DEFAULT_TAB
    finally:
        handle.endGroup()
    return tab_idx


def write_last_doc_view(view: EDocView) -> None:
    """!
    @brief Write the last document view to persistent storage.
    @param view : document view.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_DOC_VIEW, view.value)
    handle.endGroup()


def read_last_doc_view() -> EDocView:
    """!
    @brief Read the last document view from persistent storage.
    @return last document view.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        view_index = int(get_registry_value(handle, KEY_DOC_VIEW))
        view = EDocView(view_index)
    except Exception as e:
        log.debug("Last View not found, using default values (%s)", str(e))
        view = DEFAULT_DOC_VIEW
    finally:
        handle.endGroup()
    return view


def write_theme_settings(theme: ETheme) -> None:
    """!
    @brief Write the theme settings to persistent storage.
    @param theme : current theme.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_THEME, theme.value)
    handle.endGroup()


def read_theme_settings() -> ETheme:
    """!
    @brief Read the theme settings from persistent storage.
    @return Theme settings (enum ETheme).
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        theme_value = get_registry_value(handle, KEY_THEME)
        theme = ETheme(theme_value)
    except Exception as e:
        log.debug("Theme settings not found, using default values (%s)", str(e))
        theme = DEFAULT_THEME
    finally:
        handle.endGroup()
    return theme


def write_window_state(geometry: QByteArray, state: QByteArray | None = None, name: str = "") -> None:
    """!
    @brief Write the window geometry and state to persistent storage.
    @param geometry : geometry (position, size) of the window as QByteArray.
    @param state : state (dock widgets etc.) of the window as QByteArray, None if the window has no state.
    @param name : name of a dialog, empty for the main window.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(f"{name}{KEY_GEOMETRY}", geometry)
    if state is not None:
        handle.setValue(f"{name}{KEY_STATE}", state)
    handle.endGroup()


def read_window_state(name: str = "") -> tuple[QByteArray | None, QByteArray | None]:
    """!
    @brief Read the window geometry and state from persistent storage.
    @param name : name of a dialog, empty for the main window.
    @return window geometry and state as QByteArray, None for values that are not stored.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        geometry = get_registry_value(handle, f"{name}{KEY_GEOMETRY}")
        state = get_registry_value(handle, f"{name}{KEY_STATE}", is_value_required=False)
    except Exception as e:
        log.debug("WindowsSettings not found, using default values (%s)", str(e))
        geometry = state = None
    finally:
        handle.endGroup()
    return geometry, state


def write_dismissed_version(version: str) -> None:
    """!
    @brief Write the version whose update banner has been closed to persistent storage.
    @param version : version that is not shown again.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_DISMISSED_VERSION, version)
    handle.endGroup()


def read_dismissed_version() -> str:
    """!
    @brief Read the version whose update banner has been closed from persistent storage.
    @return version that is not shown again.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        version = str(get_registry_value(handle, KEY_DISMISSED_VERSION))
        Version(version)  # try if valid version
    except Exception as e:
        log.debug("Update version settings not found, using default values (%s)", str(e))
        version = DEFAULT_DISMISSED_VERSION
    finally:
        handle.endGroup()
    return version


def write_last_dir(dir_path: str) -> None:
    """!
    @brief Write the last directory to persistent storage.
    @param dir_path : directory path.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_LAST_DIR_PATH, dir_path)
    handle.endGroup()


def read_last_dir() -> str:
    """!
    @brief Read the last directory from persistent storage.
    @return directory path.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        dir_path = str(get_registry_value(handle, KEY_LAST_DIR_PATH))
    except Exception as e:
        log.debug("Last directory settings not found, using default values (%s)", str(e))
        dir_path = DEFAULT_LAST_DIR_PATH
    finally:
        handle.endGroup()
    return dir_path


def write_invoice_option(invoice_option: EInvoiceOption) -> None:
    """!
    @brief Write the invoice option to persistent storage.
    @param invoice_option : current invoice option.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_INVOICE_OPTION, invoice_option.value)
    handle.endGroup()


def read_invoice_option() -> EInvoiceOption:
    """!
    @brief Read the invoice option from persistent storage.
    @return current invoice option.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        invoice_option = EInvoiceOption(get_registry_value(handle, KEY_INVOICE_OPTION))
    except Exception as e:
        log.debug("Invoice option not found, using default values (%s)", str(e))
        invoice_option = DEFAULT_INVOICE_OPTION
    finally:
        handle.endGroup()
    return invoice_option


def write_qr_code_settings(is_enabled: bool) -> None:
    """!
    @brief Write the QR code settings to persistent storage.
    @param is_enabled : True to enable the QR code.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_QR_CODE, is_enabled)
    handle.endGroup()


def read_qr_code_settings() -> bool:
    """!
    @brief Read the QR code settings from persistent storage.
    @return True if QR code is enabled.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        is_enabled = bool(get_registry_value(handle, KEY_QR_CODE) == "true")
    except Exception as e:
        log.debug("QR Code not found, using default values (%s)", str(e))
        is_enabled = DEFAULT_QR_CODE
    finally:
        handle.endGroup()
    return is_enabled


def write_record_income(is_enabled: bool) -> None:
    """!
    @brief Write the setting to record a created invoice as income to persistent storage.
    @param is_enabled : True to record a created invoice as income.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_RECORD_INCOME, is_enabled)
    handle.endGroup()


def read_record_income() -> bool:
    """!
    @brief Read the setting to record a created invoice as income from persistent storage.
    @return True if a created invoice shall be recorded as income.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        is_enabled = get_registry_value(handle, KEY_RECORD_INCOME) in (True, "true")
    except Exception as e:
        log.debug("Record income setting not found, using default values (%s)", str(e))
        is_enabled = DEFAULT_RECORD_INCOME
    finally:
        handle.endGroup()
    return is_enabled


def write_beverage_mode(is_enabled: bool) -> None:
    """!
    @brief Write the beverage dealer mode setting to persistent storage.
    @param is_enabled : True to enable beverage dealer mode.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_SETTINGS)
    handle.setValue(KEY_BEVERAGE_MODE, is_enabled)
    handle.endGroup()


def read_beverage_mode() -> bool:
    """!
    @brief Read the beverage dealer mode setting from persistent storage.
    @return True if beverage dealer mode is enabled.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_SETTINGS)
        is_enabled = bool(get_registry_value(handle, KEY_BEVERAGE_MODE) == "true")
    except Exception as e:
        log.debug("Beverage mode not found, using default values (%s)", str(e))
        is_enabled = DEFAULT_BEVERAGE_MODE
    finally:
        handle.endGroup()
    return is_enabled


def write_table_column(key: str, config: dict[str, bool]) -> None:
    """!
    @brief Write the column configuration to persistent storage.
    @param key : table key name.
    @param config : column configuration.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_TABLE_COLUMN)
    handle.setValue(key, config)
    handle.endGroup()


def read_table_column(key: str) -> dict[str, bool]:
    """!
    @brief Read the column configuration from persistent storage.
    @param key : table key name.
    @return column configuration.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_TABLE_COLUMN)
        config = get_registry_value(handle, key)
    except Exception as e:
        log.debug("Column settings not found, using default values (%s)", str(e))
        config = DEFAULT_COLUMN
    finally:
        handle.endGroup()
    return config if isinstance(config, dict) else {}


def write_ai_type(ai_type: EAiType) -> None:
    """!
    @brief Write the AI type settings to persistent storage.
    @param ai_type : current AI type.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_AI_TYPE, ai_type.value)
    handle.endGroup()


def read_ai_type() -> EAiType:
    """!
    @brief Read the AI type settings from persistent storage.
    @return AI type settings (enum EAiType).
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        ai_type_value = get_registry_value(handle, KEY_AI_TYPE)
        ai_type = EAiType(ai_type_value)
    except Exception as e:
        log.debug("AI type settings not found, using default values (%s)", str(e))
        ai_type = DEFAULT_AI_TYPE
    finally:
        handle.endGroup()
    return ai_type


def write_gpt_model(model: str) -> None:
    """!
    @brief Write the GPT model settings to persistent storage.
    @param model : model name.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_GPT_MODEL, model)
    handle.endGroup()


def read_gpt_model() -> str:
    """!
    @brief Read the GPT model settings from persistent storage.
    @return GPT model name.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        model = str(get_registry_value(handle, KEY_GPT_MODEL))
    except Exception as e:
        log.debug("GPT model settings not found, using default values (%s)", str(e))
        model = NO_STORED_MODEL
    finally:
        handle.endGroup()
    return model


def write_gemini_model(model: str) -> None:
    """!
    @brief Write the Gemini model settings to persistent storage.
    @param model : model name.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_GEMINI_MODEL, model)
    handle.endGroup()


def read_gemini_model() -> str:
    """!
    @brief Read the Gemini model settings from persistent storage.
    @return Gemini model name.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        model = str(get_registry_value(handle, KEY_GEMINI_MODEL))
    except Exception as e:
        log.debug("Gemini model settings not found, using default values (%s)", str(e))
        model = NO_STORED_MODEL
    finally:
        handle.endGroup()
    return model


def write_mistral_model(model: str) -> None:
    """!
    @brief Write the Mistral model settings to persistent storage.
    @param model : model name.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_MISTRAL_MODEL, model)
    handle.endGroup()


def read_mistral_model() -> str:
    """!
    @brief Read the Mistral model settings from persistent storage.
    @return Mistral model name.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        model = str(get_registry_value(handle, KEY_MISTRAL_MODEL))
    except Exception as e:
        log.debug("Mistral model settings not found, using default values (%s)", str(e))
        model = NO_STORED_MODEL
    finally:
        handle.endGroup()
    return model


def write_groq_model(model: str) -> None:
    """!
    @brief Write the Groq model settings to persistent storage.
    @param model : model name.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_GROQ_MODEL, model)
    handle.endGroup()


def read_groq_model() -> str:
    """!
    @brief Read the Groq model settings from persistent storage.
    @return Groq model name.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        model = str(get_registry_value(handle, KEY_GROQ_MODEL))
    except Exception as e:
        log.debug("Groq model settings not found, using default values (%s)", str(e))
        model = NO_STORED_MODEL
    finally:
        handle.endGroup()
    return model


def write_ollama_model(model: str) -> None:
    """!
    @brief Write the Ollama model settings to persistent storage.
    @param model : model name.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_OLLAMA_MODEL, model)
    handle.endGroup()


def read_ollama_model() -> str:
    """!
    @brief Read the Ollama model settings from persistent storage.
    @return Ollama model name.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        model = str(get_registry_value(handle, KEY_OLLAMA_MODEL))
    except Exception as e:
        log.debug("Ollama model settings not found, using default values (%s)", str(e))
        model = NO_STORED_MODEL
    finally:
        handle.endGroup()
    return model


def write_gpt_api_key(api_key: str) -> None:
    """!
    @brief Write GPT API key to persistent storage.
    @param api_key : current API key.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_GPT_API_KEY, _encrypt_string(api_key))
    handle.endGroup()


def read_gpt_api_key() -> str:
    """!
    @brief Read the GPT API key from persistent storage.
    @return API key.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        api_key = _decrypt_string(get_registry_value(handle, KEY_GPT_API_KEY))
    except Exception as e:
        log.debug("GPT API key not found, using default values (%s)", str(e))
        api_key = DEFAULT_GPT_API_KEY
    finally:
        handle.endGroup()
    return api_key


def write_gemini_api_key(api_key: str) -> None:
    """!
    @brief Write Gemini API key to persistent storage.
    @param api_key : current API key.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_GEMINI_API_KEY, _encrypt_string(api_key))
    handle.endGroup()


def read_gemini_api_key() -> str:
    """!
    @brief Read the Gemini API key from persistent storage.
    @return API key.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        api_key = _decrypt_string(get_registry_value(handle, KEY_GEMINI_API_KEY))
    except Exception as e:
        log.debug("Gemini API key not found, using default values (%s)", str(e))
        api_key = DEFAULT_GEMINI_API_KEY
    finally:
        handle.endGroup()
    return api_key


def write_mistral_api_key(api_key: str) -> None:
    """!
    @brief Write Mistral API key to persistent storage.
    @param api_key : current API key.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_MISTRAL_API_KEY, _encrypt_string(api_key))
    handle.endGroup()


def read_mistral_api_key() -> str:
    """!
    @brief Read the Mistral API key from persistent storage.
    @return API key.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        api_key = _decrypt_string(get_registry_value(handle, KEY_MISTRAL_API_KEY))
    except Exception as e:
        log.debug("Mistral API key not found, using default values (%s)", str(e))
        api_key = DEFAULT_MISTRAL_API_KEY
    finally:
        handle.endGroup()
    return api_key


def write_groq_api_key(api_key: str) -> None:
    """!
    @brief Write Groq API key to persistent storage.
    @param api_key : current API key.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_AI)
    handle.setValue(KEY_GROQ_API_KEY, _encrypt_string(api_key))
    handle.endGroup()


def read_groq_api_key() -> str:
    """!
    @brief Read the Groq API key from persistent storage.
    @return API key.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_AI)
        api_key = _decrypt_string(get_registry_value(handle, KEY_GROQ_API_KEY))
    except Exception as e:
        log.debug("Groq API key not found, using default values (%s)", str(e))
        api_key = DEFAULT_GROQ_API_KEY
    finally:
        handle.endGroup()
    return api_key


def write_fints_blz(blz: str) -> None:
    """!
    @brief Write the FinTS BLZ to persistent storage.
    @param blz : bank code (Bankleitzahl).
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_FINTS)
    handle.setValue(KEY_BLZ, blz)
    handle.endGroup()


def read_fints_blz() -> str:
    """!
    @brief Read the FinTS BLZ from persistent storage.
    @return bank code (Bankleitzahl).
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_FINTS)
        blz = str(get_registry_value(handle, KEY_BLZ))
    except Exception as e:
        log.debug("FinTS BLZ not found, using default values (%s)", str(e))
        blz = DEFAULT_BLZ
    finally:
        handle.endGroup()
    return blz


def write_fints_url(url: str) -> None:
    """!
    @brief Write the FinTS URL to persistent storage.
    @param url : FinTS server URL.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_FINTS)
    handle.setValue(KEY_URL, url)
    handle.endGroup()


def read_fints_url() -> str:
    """!
    @brief Read the FinTS URL from persistent storage.
    @return FinTS server URL.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_FINTS)
        url = str(get_registry_value(handle, KEY_URL))
    except Exception as e:
        log.debug("FinTS URL not found, using default values (%s)", str(e))
        url = DEFAULT_URL
    finally:
        handle.endGroup()
    return url


def write_fints_auth_data(user_id: str, pin: str) -> None:
    """!
    @brief Write FinTS authentication data to persistent storage.
    @param user_id : FinTS user ID.
    @param pin : FinTS PIN.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_FINTS)
    handle.setValue(KEY_USER_ID, _encrypt_string(user_id))
    handle.setValue(KEY_PIN, _encrypt_string(pin))
    handle.endGroup()


def read_fints_auth_data() -> tuple[str, str]:
    """!
    @brief Read the FinTS authentication data from persistent storage.
    @return user ID and PIN.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_FINTS)
        user_id = _decrypt_string(get_registry_value(handle, KEY_USER_ID))
        pin = _decrypt_string(get_registry_value(handle, KEY_PIN))
    except Exception as e:
        log.debug("FinTS Auth data not found, using default values (%s)", str(e))
        user_id = DEFAULT_USER_ID
        pin = DEFAULT_PIN
    finally:
        handle.endGroup()
    return user_id, pin


def write_fints_iban(iban: str) -> None:
    """!
    @brief Write the FinTS IBAN to persistent storage.
    @param iban : bank account IBAN.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_FINTS)
    handle.setValue(KEY_IBAN, iban)
    handle.endGroup()


def read_fints_iban() -> str:
    """!
    @brief Read the FinTS IBAN from persistent storage.
    @return bank account IBAN.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_FINTS)
        iban = str(get_registry_value(handle, KEY_IBAN))
    except Exception as e:
        log.debug("FinTS IBAN not found, using default values (%s)", str(e))
        iban = DEFAULT_IBAN
    finally:
        handle.endGroup()
    return iban


def write_fints_tan_mechanism(tan_mechanism: str) -> None:
    """!
    @brief Write the FinTS TAN mechanism to persistent storage.
    @param tan_mechanism : TAN mechanism.
    """
    handle = get_settings_handle()
    handle.beginGroup(SECTION_FINTS)
    handle.setValue(KEY_TAN_MECHANISM, tan_mechanism)
    handle.endGroup()


def read_fints_tan_mechanism() -> str:
    """!
    @brief Read the FinTS TAN mechanism from persistent storage.
    @return TAN mechanism.
    """
    handle = get_settings_handle()
    try:
        handle.beginGroup(SECTION_FINTS)
        tan_mechanism = str(get_registry_value(handle, KEY_TAN_MECHANISM))
    except Exception as e:
        log.debug("FinTS TAN mechanism not found, using default values (%s)", str(e))
        tan_mechanism = DEFAULT_TAN_MECHANISM
    finally:
        handle.endGroup()
    return tan_mechanism
