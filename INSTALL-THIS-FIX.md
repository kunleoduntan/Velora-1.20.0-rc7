# Installing velora-1.19.2 (with VeloraERP 2.106.2)

Only VeloraERP changed (2.106.1 -> 2.106.2). Framework, ProjectOne, Governance and Admin are the same versions.

On the server:

    sudo /srv/velora/venv/bin/pip install --no-index --no-deps --force-reinstall wheels/velora_erp-2.106.2-py3-none-any.whl
    sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora upgrade
    sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora install-app velora_governance
    sudo systemctl restart velora

If maintenance mode is still on from the earlier failed update:

    sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora maintenance off
