from unittest.mock import patch

from django.test import SimpleTestCase


class VaultClientTests(SimpleTestCase):
    def test_standalone_skips_vault(self):
        from platform_config import vault_client

        with patch.object(vault_client, 'USE_VAULT', False):
            with patch.object(vault_client, '_load_secret') as load_secret:
                value = vault_client.get_secret('password', env_var='MISSING_DB_PASSWORD', default='fallback')
        self.assertEqual(value, 'fallback')
        load_secret.assert_not_called()

    def test_env_override_wins_before_vault(self):
        from platform_config import vault_client

        with patch.object(vault_client, 'USE_VAULT', True):
            with patch.dict('os.environ', {'DB_PASSWORD': 'from-env'}):
                with patch.object(vault_client, '_load_secret') as load_secret:
                    value = vault_client.get_secret('password', env_var='DB_PASSWORD', default='fallback')
        self.assertEqual(value, 'from-env')
        load_secret.assert_not_called()
