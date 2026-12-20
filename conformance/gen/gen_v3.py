"""Cases added for spec v0.3."""
from gen_lib import *

NAME = 'claude-code-multi-account'


def od(id, desc, config, state, plat='linux', home=None, env=None):
    mk(id, desc, 'B1', op('os_dirs'), ok({'config': config, 'state': state}), plat=plat, home=home, env=env, nohome=True)


L = '/home/p/'
od('b1-os-dirs-linux-defaults', 'linux without XDG variables uses ~/.config and ~/.local/state',
   L + '.config/' + NAME, L + '.local/state/' + NAME)
od('b1-os-dirs-linux-xdg-set', 'absolute XDG_CONFIG_HOME and XDG_STATE_HOME are used',
   '/xdg/cfg/' + NAME, '/xdg/st/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cfg', 'XDG_STATE_HOME': '/xdg/st'})
od('b1-os-dirs-linux-xdg-empty', 'an empty XDG value falls back',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'XDG_CONFIG_HOME': '', 'XDG_STATE_HOME': ''})
od('b1-os-dirs-linux-xdg-relative', 'a relative XDG value is ignored',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'XDG_CONFIG_HOME': 'cfg', 'XDG_STATE_HOME': './st'})
od('b1-os-dirs-linux-xdg-normalised', 'a trailing slash and .. are resolved lexically',
   '/xdg/other/' + NAME, '/xdg/st/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cfg/../other/', 'XDG_STATE_HOME': '/xdg/./st//'})
od('b1-os-dirs-linux-only-config-set', 'only XDG_CONFIG_HOME set: state still falls back',
   '/xdg/cfg/' + NAME, L + '.local/state/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cfg'})
od('b1-os-dirs-linux-only-state-set', 'only XDG_STATE_HOME set: config still falls back',
   L + '.config/' + NAME, '/xdg/st/' + NAME, env={'XDG_STATE_HOME': '/xdg/st'})
od('b1-os-dirs-linux-env-name-exact', 'variable names are matched exactly (case sensitive)',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'xdg_config_home': '/xdg/cfg', 'XDG_STATE_HOME ': '/xdg/st'})
od('b1-os-dirs-linux-home-trailing-sep', 'a home with a trailing separator and a double slash is normalised',
   '/home/p/.config/' + NAME, '/home/p/.local/state/' + NAME, home='/home/p//')
od('b1-os-dirs-linux-xdg-nfc', 'a decomposed character in an XDG value is composed',
   '/xdg/caf\u00e9/' + NAME, '/home/p/.local/state/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cafe\u0301'})
od('b1-os-dirs-linux-home-nfc', 'a decomposed character in home is composed',
   '/home/jos\u00e9/.config/' + NAME, '/home/jos\u00e9/.local/state/' + NAME, home='/home/jose\u0301')
D = '/Users/p/Library/Application Support/' + NAME
od('b1-os-dirs-darwin-defaults', 'darwin uses Library/Application Support for both', D, D, plat='darwin')
od('b1-os-dirs-darwin-ignores-xdg', 'darwin never reads XDG variables', D, D, plat='darwin',
   env={'XDG_CONFIG_HOME': '/xdg/cfg', 'XDG_STATE_HOME': '/xdg/st'})
od('b1-os-dirs-darwin-ignores-appdata', 'darwin never reads APPDATA either', D, D, plat='darwin',
   env={'APPDATA': '/a', 'LOCALAPPDATA': '/b'})
od('b1-os-dirs-win32-defaults', 'win32 without variables uses AppData\\Roaming and AppData\\Local',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32')
od('b1-os-dirs-win32-set', 'APPDATA and LOCALAPPDATA are used when absolute',
   'D:\\Roam\\' + NAME, 'D:\\Loc\\' + NAME, plat='win32', env={'APPDATA': 'D:\\Roam', 'LOCALAPPDATA': 'D:\\Loc\\'})
od('b1-os-dirs-win32-relative', 'a relative or drive-less value falls back',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32',
   env={'APPDATA': 'AppData', 'LOCALAPPDATA': '\\\\foo'})
od('b1-os-dirs-win32-drive-relative', 'a drive letter without a separator is not absolute',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32',
   env={'APPDATA': 'D:Roam', 'LOCALAPPDATA': ''})
od('b1-os-dirs-win32-forward-slash', 'a forward slash after the drive letter is absolute and joined with backslashes',
   'D:\\Roam\\x\\' + NAME, 'E:\\Loc\\' + NAME, plat='win32', env={'APPDATA': 'D:/Roam/x', 'LOCALAPPDATA': 'e:/Loc'.replace('e', 'E')})
od('b1-os-dirs-win32-home-forward-slash', 'a forward slash home is normalised to backslashes',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32', home='C:/Users/p/')
od('b1-os-dirs-win32-ignores-xdg', 'win32 does not read XDG variables',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32',
   env={'XDG_CONFIG_HOME': 'D:\\x', 'XDG_STATE_HOME': 'D:\\y'})
od('b1-os-dirs-linux-ignores-appdata', 'linux does not read APPDATA',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'APPDATA': '/a', 'LOCALAPPDATA': '/b'})
