# Awox SL-W10

Home Assistant light for an Awox SL-W10 speaker. It controls power, brightness, white color temperature, and RGB over the speaker's UPnP light services.

This repository is not in the HACS default store. Add it as a custom repository.

## Install with HACS

1. In HACS, open **Integrations**.
2. Open the menu at the top right and choose **Custom repositories**.
3. Paste the GitHub address of this repository and set the category to **Integration**.
4. Find **Awox SL-W10** in HACS and download it.
5. Restart Home Assistant.
6. Open **Settings → Devices & services → Add integration**, choose **Awox SL-W10**, and enter the speaker's address on the home network.

The light port is chosen each time the speaker starts. The integration finds it and remembers it.
