# Setup and sign-in guide

This guide starts the backend and opens the farmer app on an Android emulator or an Android phone connected by USB. Commands are run from the repository root unless stated otherwise.

## What you need

- Python 3.12 and the ability to create a virtual environment, or Docker with Docker Compose.
- Flutter and the Android development tools, including `adb`. Run `flutter doctor` to check your installation.
- An Android emulator, or an Android phone with developer options and USB debugging enabled.

Choose **one** of the backend options below. Keep the backend running while using the app.

## Option A: Start the backend with SQLite

Open a terminal in the repository root:

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements/development.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver 127.0.0.1:8000
```

The example environment sets `SKIP_GIS=1`, which uses SQLite and substitutes JSON fields for GIS fields. It is convenient for a local demo, but it does not test real spatial database behavior. If you already have `backend/.env`, keep it and check its settings instead of overwriting it.

## Option B: Start the backend with Docker and PostGIS

With Docker running, open a terminal in the repository root:

```sh
docker compose up --build
```

Once the backend has started, open a second terminal in the repository root and create the demo data:

```sh
docker compose exec backend python manage.py seed_demo_data
```

The first build can take several minutes. Docker Compose starts PostGIS, Redis, and the backend; it does not start the Flutter app. Stop the stack with `docker compose down` from the repository root. Database data is retained in a Docker volume.

For either option, check that the API documentation page opens on the computer at [http://127.0.0.1:8000/api/docs/](http://127.0.0.1:8000/api/docs/). The generated API schema has known omissions, so consult the code when integrating endpoints.

## Open the Android app

1. Start an Android emulator in Android Studio, or connect your phone by USB and approve the USB debugging prompt on the phone.
2. In a new terminal, confirm Flutter and ADB can see the device:

   ```sh
   flutter devices
   adb devices
   ```

   The device should be listed as `device` by ADB. If more than one Android device is connected, select one with `adb -s DEVICE_ID` and `flutter run -d DEVICE_ID` in the commands below.
3. Forward port 8000 from the Android device to the development computer:

   ```sh
   adb reverse tcp:8000 tcp:8000
   ```

4. From the repository root, install Flutter packages and start the app:

   ```sh
   cd mobile/ulimi_connect
   flutter pub get
   flutter run
   ```

   The app talks to `http://127.0.0.1:8000/api/v1` by default; pass `--dart-define=BASE_URL=...` only to use a backend elsewhere. Flutter builds and launches the app on the selected device. Keep this terminal open. `adb reverse` makes `127.0.0.1:8000` on the Android device reach the backend on your computer; repeat the command after reconnecting the device if necessary. Press `q` in the Flutter terminal to stop the app.

## Sign in to the farmer app

The demo data command creates verified farmer profiles and accounts. In the app:

1. Enter NRC **`111111/11/1`** and password **`UlimiConnect@2026!`**.
2. Request the verification code, then enter **`123456`** and submit it. In the default development configuration any six-digit OTP is accepted after requesting a code; an SMS gateway is not needed for this demo.
3. The farmer dashboard opens after successful sign-in. The cooperative leader demo uses NRC **`333333/33/3`** with the same password.

The farmer app's sign-in screen expects an NRC, not the email address. The seeded farmer email is `farmer.demo@ulimiconnect.local`; other role accounts are listed in the [main README](README.md#demo-accounts) for API use. The USSD demo PIN `1234` is separate from the app password and OTP.

Demo accounts and the permissive OTP setting are for local development only. Running `seed_demo_data` again resets the demo accounts' passwords to the default; do not run it against a production database.

## If something does not work

- **App cannot reach the server:** confirm the backend is running, visit the API docs on the computer, check `adb devices`, and run `adb reverse tcp:8000 tcp:8000` again. A message such as "Cannot reach the server" on the phone means the app cannot reach your computer, not that the phone is offline. If the server address was changed in the app's settings, reset it to the default there.
- **Device is missing:** start the emulator or approve USB debugging on the phone; run `flutter doctor`, `flutter devices`, and `adb devices`.
- **Sign-in fails:** confirm `seed_demo_data` completed, use the farmer NRC and password exactly, and request an OTP before entering the six-digit code. The permissive OTP behavior applies only when enabled in development settings.
- **Port 8000 is in use:** stop the other process or choose another host port and update both sides of `adb reverse` and `BASE_URL` consistently.

The app currently contains farmer profile, market prices, payments, CropGuard and related screens. Marketplace listing and buyer screens are not yet built. Firebase push notifications also require a new project configuration; see the [mobile README](mobile/ulimi_connect/README.md#firebase).
