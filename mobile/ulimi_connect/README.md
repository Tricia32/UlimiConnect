# Ulimi Connect: farmer app

Flutter app for smallholder farmers using Ulimi Connect. It talks to the Django backend in `../../backend`.

## Features

- Sign-up and sign-in with phone OTP, NRC and password, and optional biometric login
- Farmer profile, verification status and a farmer ID card with QR code
- Market prices
- Payment history and receipts
- CropGuard: on-device crop disease detection from a photo
- FarmerScore
- Cooperative roster and group payment report
- Nominees: trusted people who can act for the farmer
- Notifications
- English, Bemba, Nyanja and Tonga

Produce listings and buyer contact exist in the backend API and do not have screens in this app yet.

## Run

```sh
flutter pub get
flutter run --dart-define=BASE_URL=http://10.0.2.2:8000/api/v1
```

`10.0.2.2` reaches a backend on the host machine from the Android emulator, and is the default. On a physical device, use the machine's LAN address, or set the server URL in the app under Settings > Server Configuration.

## Checks

```sh
flutter analyze
flutter test
```

## Firebase

`lib/firebase_options.dart`, `firebase.json` and `android/app/google-services.json` still hold the configuration of the AgroChain Firebase project this app was derived from. The app does not initialise Firebase, and the Google services Gradle plugin is disabled in `android/app/build.gradle.kts` because the Android application id is now `com.ulimiconnect.farmer`. To use push notifications, create a Firebase project for that id, replace those three files, and enable the plugin again.
