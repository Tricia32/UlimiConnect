# Ulimi Connect: farmer app

Flutter app for smallholder farmers using Ulimi Connect. It talks to the Django backend in `../../backend`.

## Features

- Farmer sign-in with a registered phone number, password and OTP, with optional biometric login
- Farmer profile, verification status and a farmer ID card with QR code
- Market prices
- Payment history and receipts
- CropGuard: on-device crop disease detection from a photo
- FarmerScore
- Cooperative roster and group payment report
- Nominees: trusted people who can act for the farmer
- Notifications
- English, Bemba, Nyanja and Tonga

Farmers manage lots and compare net offers. Buyers register and search in Buyer mode. Drivers can quote from Assigned deliveries. See [the pilot walkthrough](../../PILOT.md).

## Run

```sh
adb reverse tcp:8000 tcp:8000
flutter pub get
flutter run --dart-define=BASE_URL=http://127.0.0.1:8000/api/v1
```

Start the backend first and connect an Android emulator or a USB-debugging-enabled phone. `adb reverse` forwards the device's port 8000 to the computer. The app defaults to `http://127.0.0.1:8000/api/v1`, so after `adb reverse` a plain `flutter run` reaches the local backend. See the [setup and sign-in guide](../../SETUP_AND_SIGN_IN.md) for full steps and demo credentials.

## Checks

```sh
flutter analyze
flutter test
```

## Firebase

`lib/firebase_options.dart`, `firebase.json` and `android/app/google-services.json` still hold the configuration of the AgroChain Firebase project this app was derived from. The app does not initialise Firebase, and the Google services Gradle plugin is disabled in `android/app/build.gradle.kts` because the Android application id is now `com.ulimiconnect.farmer`. To use push notifications, create a Firebase project for that id, replace those three files, and enable the plugin again.
