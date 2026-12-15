bool isValidSignInPhone(String value) {
  final phone = value.replaceAll(RegExp(r'\s+'), '');
  return RegExp(r'^(?:\+260|260|0)[79]\d{8}$').hasMatch(phone);
}
