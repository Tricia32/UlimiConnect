import 'package:flutter_test/flutter_test.dart';
import 'package:ulimi_connect/core/error/app_exception.dart';
import 'package:ulimi_connect/core/formatters/nrc_formatter.dart';
import 'package:ulimi_connect/features/auth/registration/models/registration_draft.dart';

void main() {
  test('ErrorHandler.parseHttpErrorBody unwraps normalized backend error objects', () {
    final serverErr = ErrorHandler.parseHttpErrorBody(
      {
        'error': {
          'code': 'INTERNAL_SERVER_ERROR',
          'message': 'Internal server error',
          'details': null,
          'request_id': '0cc64413-189e-4250-8c03-857825a9e20e',
        },
      },
      statusCode: 500,
    );
    expect(
      serverErr,
      'Server error while processing your request. Please try again.',
    );

    final validationErr = ErrorHandler.parseHttpErrorBody(
      {
        'error': {
          'code': 'VALIDATION_ERROR',
          'message': 'This password is too common.',
          'details': {
            'non_field_errors': ['This password is too common.'],
          },
          'request_id': 'req-1',
        },
      },
      statusCode: 400,
    );
    expect(validationErr, 'This password is too common.');
  });

  test('RegistrationDraft normalizes +2600 phone prefix and includes password', () {
    const draft = RegistrationDraft(
      phoneNumber: '+2600973586757',
      password: 'FarmerPass123',
      firstName: 'Peter',
      lastName: 'Kalembe',
      gender: 'M',
      nrcNumber: '123456/65/1',
      province: 'Copperbelt',
      district: 'Luanshya',
      campExtension: 'Luanshya East Camp',
      ward: 'Kamirenda',
      farmingType: 'SUBSISTENCE',
      totalLandHectares: '2',
      cultivatedHectares: '1',
      primaryCrop: 'Cassava',
      payoutMethod: 'mobile_money',
      email: 'Kalembepe@gmail.com',
      mobileMoneyNumber: '0973586757',
    );

    final payload = draft.toSubmissionPayload();
    expect(payload['phone_number'], '+260973586757');
    expect(payload['mobile_money_number'], '+260973586757');
    expect(payload['password'], 'FarmerPass123');
  });

  test('NrcInputFormatter caps Zambian NRC at 9 digits (XXXXXX/XX/X)', () {
    final formatter = NrcInputFormatter();
    final formatted = formatter.formatEditUpdate(
      TextEditingValue.empty,
      const TextEditingValue(text: '1234567890'),
    );
    expect(formatted.text, '123456/78/9');
  });
}
