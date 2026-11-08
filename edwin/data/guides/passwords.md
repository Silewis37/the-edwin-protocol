# Passwords & contacts

## Contacts: one list per person
- **Settings → Contacts:** choose whose list, then add, edit, delete, or **Import .vcf** (iPhone: iCloud.com → Contacts → select all → Export vCard; Android / Google: Google Contacts → Export → vCard).
- By voice: "Edwin, add Mike Torres, 919 555 0102, my business partner", "What's Mom's number?", "Change Ana's email to…".
- Edwin uses the list of **whoever he recognises** (voice, phone number or PIN, or the device's profile). The HUD's **Contacts** panel follows the speaker. When he doesn't recognise the voice, there's **no contact list at all**.
- Give people the **Their own contacts** area in People & voices → Access (all presets include it).

## Password vault
Each person has their own vault, encrypted on your computer with AES-256. On Windows the key is also locked to your Windows account. **Edwin's AI never sees a password**: it can only ask for a login to be typed, and you reveal passwords yourself in Settings.

### Set it up (Settings → Passwords)
1. **Set a vault PIN.** It's the backup way in.
2. **Enroll your face:** *Enroll face with webcam* (5 pictures; turn your head slightly) or *Upload photos of me* (clear, front-facing, just you). The first time, Edwin downloads OpenCV's small face models (about 40 MB). Only face prints are kept, never the photos.
3. **Per computer:** Edwin checks each computer for Windows Hello. Your **laptop** shows *Windows Hello ✓*. Your **desktop** (webcam only) uses the face check. Leave *Best available* or pick a method for each computer.
4. **Settings → General → This device is the computer:** pick the computer for each browser, so Edwin types on, and checks with, the right one.
5. **Add logins**, or **Import CSV** from Chrome or Edge: Settings → Passwords → ⋮ → Export passwords. Delete the exported CSV afterwards, because it isn't encrypted.

### Use it
- Click the **username box** on the sign-in page, then say **"Edwin, log me in to Netflix."**
- Edwin confirms it's you with Windows Hello on the laptop, or the webcam face check (or PIN) on the desktop.
- Then he types username → Tab → password → Enter into the window in front.
- He only types when the window's title matches the site (e.g. "Netflix - Google Chrome"), so a password never lands in a chat by accident.
- **"Make a new password for Hulu and type it":** for sign-up and change-password forms.
- The vault stays open for 5 minutes after you verify (Settings → Advanced → vault_unlock_minutes), or say **"lock my passwords"**.

### Good to know
- **Webcam vs Windows Hello:** the webcam check needs several matching frames and refuses a frozen image, but a good photo or video of you could still fool it. Windows Hello uses an infrared camera or fingerprint and can't be fooled that way. Use Hello where you have it.
- Windows Hello confirms the PC's Windows account, so it only opens the **owner's** vault. Others use their face or PIN.
- You can't open someone else's vault without their face or PIN, even as the owner.
- On the laptop, update Edwin there too (it needs this version to type logins and use Windows Hello).
- On Windows, the Windows Hello prompt may open behind other windows. Check the taskbar if you don't see it.
