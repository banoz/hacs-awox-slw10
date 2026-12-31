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

## Audio

Sound is a separate Home Assistant integration. Open **Settings → Devices & services → Add integration**, choose **DLNA Digital Media Renderer**, and select the speaker if it appears. When the list only offers a manual connection, paste the speaker's MediaRenderer description address, which looks like `http://192.168.1.50:57478/aw`. That port is chosen when the speaker starts, so the address changes after a restart. The speaker fetches `http` streams only. A station address that starts with `https://`, or redirects to one, stops with an error. Music Assistant can play those stations: add the speaker under **Settings → Players → Player support → DLNA**, enable the advanced setting, and put the speaker's IP address in **Manual device addresses**. Music Assistant then fetches the station and sends the speaker an `http` stream.
