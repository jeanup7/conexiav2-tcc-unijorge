import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';

import '../firebase_options.dart';

FirebaseOptions firebaseForEnvironment() {
  const project = String.fromEnvironment('FIREBASE_PROJECT_ID');
  if (!kReleaseMode && project.isEmpty) {
    return DefaultFirebaseOptions.currentPlatform;
  }
  const key = String.fromEnvironment('FIREBASE_API_KEY');
  const app = String.fromEnvironment('FIREBASE_APP_ID');
  const sender = String.fromEnvironment('FIREBASE_MESSAGING_SENDER_ID');
  const api = String.fromEnvironment('API_URL');
  final uri = Uri.tryParse(api);
  if ([project, key, app, sender].any((value) => value.isEmpty) ||
      uri == null ||
      uri.scheme != 'https' ||
      uri.host.isEmpty ||
      uri.userInfo.isNotEmpty ||
      uri.hasQuery ||
      uri.hasFragment ||
      const {'localhost', '127.0.0.1', '::1'}.contains(uri.host)) {
    throw StateError(
      'Configure API_URL HTTPS e as opções Firebase do ambiente no build.',
    );
  }
  return const FirebaseOptions(
    apiKey: key,
    appId: app,
    messagingSenderId: sender,
    projectId: project,
    authDomain: String.fromEnvironment('FIREBASE_AUTH_DOMAIN'),
    storageBucket: String.fromEnvironment('FIREBASE_STORAGE_BUCKET'),
    iosBundleId: String.fromEnvironment('FIREBASE_IOS_BUNDLE_ID'),
  );
}
