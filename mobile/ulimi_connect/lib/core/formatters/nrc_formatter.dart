import 'package:flutter/services.dart';

class NrcInputFormatter extends TextInputFormatter {
  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final digits = newValue.text.replaceAll(RegExp(r'\D'), '');
    final capped = digits.length > 10 ? digits.substring(0, 10) : digits;
    final buffer = StringBuffer();
    for (var i = 0; i < capped.length; i++) {
      if (i == 6 || i == 8) buffer.write('/');
      buffer.write(capped[i]);
    }
    final formatted = buffer.toString();
    final offset = newValue.selection.baseOffset;
    final newOffset = offset + (formatted.length - newValue.text.length);
    return TextEditingValue(
      text: formatted,
      selection: TextSelection.collapsed(
        offset: newOffset.clamp(0, formatted.length),
      ),
    );
  }
}
