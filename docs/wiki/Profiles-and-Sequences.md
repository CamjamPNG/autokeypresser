# Profiles and Sequences

Open **Profiles** to save the current action as a named profile. Use **Add
action** to append additional keyboard or mouse actions, then choose **Run
sequence** to replay them in order.

Profiles are stored in the user configuration directory and are separate from
`.akp` recorded macro files.

## A hotkey for one profile

Any saved profile can store a hotkey of its own. Select the profile, pick a
modifier and a key in the **Hotkey** row, then press **Save steps**. That
combination starts the profile's sequence from any app with the main window in
the background, exactly as **Run sequence** would; **Stop** and **F12** end it.

The quick-toggle hotkey, F12, and every other profile count as taken, so the
dialog names the profile that already owns a combination instead of saving a
clash, and a profile with no key in the row has no hotkey at all. A typed key
needs a modifier in front of it, so a bare letter or digit is refused, while a
bare function key such as F9 can stand alone. The hotkey lives inside the
profile's own entry in the profile file, so a file written by an older build
simply has none.

The key is not swallowed: pressing it starts the profile and the key still
reaches the app with focus, which does whatever that key does there. A bare
function key is the risky case, so pick a modifier combination when the app you
work in also uses the key.
