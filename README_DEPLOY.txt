ShadowXcheatZz Reseller Dashboard

Deploy these four files: app.py, requirements.txt, Procfile, README_DEPLOY.txt.

Deployment
1. Back up the existing SQLite database before replacing app.py.
2. Keep the same persistent DB_PATH/database volume. New columns (email, avatar) and the new customer role are added automatically on startup. Existing users, balances, orders and settings are kept.
3. Keep FFGLORY_API_KEY and ADMIN_USER/ADMIN_PASS set in your hosting environment. Never paste keys into app.py or into chat.
4. Restart/redeploy the app.

What's new in this update
- Login screen has Login and Register tabs. Register asks for username, email and password. New accounts are customers. Login still uses username and password only.
- Roles: admin, financial admin, reseller, customer.
  - Admin and resellers see everything.
  - Customers see only VPS, Glory FF Pro (store), Wallet / Top Up and My Profile.
  - Customers cannot generate keys.
- Two prices, set by the admin:
  - VPS: each RAM tier has a reseller price and a customer price.
  - Glory FF Pro: each region has a reseller price and a customer price.
  - Key products keep their existing reseller pricing (customers do not buy keys).
- My Profile (everyone): change username, email, password and profile picture. Changes need the current password. Resellers can add an email here.
- Admin: "Change user role" switches a customer to reseller or back. The user is signed out and signs in again to see the new view.
- Wallet / Top Up is open to customers so they can pay for VPS and Glory.

Security notes
- New accounts store only a password hash. Older reseller passwords are still stored in the plain column for the admin view, as before.
- Registration is open to anyone with the link. Consider adding a sign-up limit if spam appears.

Update: Automatic Discord backup
- Discord Alerts page has a third link: "Backup link (dashboard storage)". Paste a webhook from the backup channel.
- Set "Send backup every (hours)" (0.5 to 168) and click Save backup schedule. The first backup is sent right after the link is saved.
- "Send backup now" sends one immediately.
- Backups are gzipped JSON files. Discord's limit is 10 MB per file.
- No new packages needed. requirements.txt and Procfile are unchanged.

Update: sub-resellers, wallet transfers and margins
- Resellers can create sub-resellers (POST /api/subresellers). Sub-resellers cannot create more.
- Resellers send wallet money to their own sub-resellers (POST /api/transfer).
- Resellers set prices only for their sub-resellers, never below their own cost (POST /api/sub-prices).
- Purchase split: the reseller's cost goes to admin (recorded, not paid to a wallet), the difference goes to the reseller as margin.
- Admin accounts list: GET /api/admin/accounts, and per account with ?name=USERNAME.
- Backup: /api/admin/backup?gz=1 returns a smaller gzipped file. Restore accepts gzipped uploads and includes customer accounts.
- No new packages. requirements.txt and Procfile are unchanged.
- Run a restore or copy of your database on a test deploy before going live.
