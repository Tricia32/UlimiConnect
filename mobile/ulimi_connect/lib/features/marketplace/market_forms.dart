import 'package:flutter/material.dart';
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/error/app_exception.dart';
import '../../core/farmer_app_controller.dart';
import '../../core/theme.dart';
import '../auth/sign_in_phone.dart';
import '../deliveries/delivery_map.dart';

typedef Data = Map<String, dynamic>;
const marketPath = '/api/v1/marketplace/';
const units = {
  'MEDA': 'meda (5 L)',
  'KG': 'kg',
  'BAG_25KG': '25 kg bag',
  'BAG_50KG': '50 kg bag',
  'TONNE': 'tonne',
  'CRATE': 'crate',
  'BUNCH': 'bunch',
  'EACH': 'each',
};
const kinds = {
  'TRADER': 'Trader',
  'COOPERATIVE': 'Cooperative',
  'HOUSEHOLD': 'Household',
  'SCHOOL': 'School',
  'RESTAURANT': 'Restaurant',
  'SMALL_BUSINESS': 'Small business',
  'OTHER': 'Other',
};
String day(DateTime d) => d.toIso8601String().split('T').first;
String failure(ApiResponse res) =>
    ErrorHandler.parseHttpErrorBody(res.data, statusCode: res.statusCode);
LatLng? meeting(Data row) {
  final lat = double.tryParse('${row['meeting_lat']}'),
      lng = double.tryParse('${row['meeting_lng']}');
  return lat == null || lng == null ? null : LatLng(lat, lng);
}

enum Task { sell, edit, offer, quote, signup, report, rate }

class MarketForm extends StatefulWidget {
  const MarketForm(this.task, {this.row = const {}, super.key});
  final Task task;
  final Data row;
  @override
  State<MarketForm> createState() => _MarketFormState();
}

class _MarketFormState extends State<MarketForm> {
  final form = GlobalKey<FormState>();
  final values = <String, String>{};
  late final row = widget.row;
  late final task = widget.task;
  late LatLng? point = meeting(row);
  late DateTime ready =
      DateTime.tryParse('${row['available_from']}') ?? DateTime.now();
  late DateTime selected =
      ready.isAfter(DateTime.now()) ? ready : DateTime.now();
  bool consent = false,
      collect = true,
      busy = false,
      otp = false,
      verified = false;
  String? error;
  String get title => switch (task) {
        Task.sell => 'Sell produce',
        Task.edit => 'Edit listing',
        Task.offer => 'Make an offer',
        Task.quote => 'Quote for transport',
        Task.signup => 'Buyer registration',
        Task.report => 'Report listing',
        Task.rate => 'Rate this sale'
      };
  Widget entry(
    String key,
    String label, {
    bool optional = false,
    bool amount = false,
    TextInputType? keyboard,
    int limit = 100,
  }) {
    final password = key == 'password';
    return TextFormField(
      key: ValueKey(key),
      initialValue: values[key] ?? row[key]?.toString() ?? '',
      obscureText: password,
      autocorrect: !password,
      keyboardType: amount
          ? const TextInputType.numberWithOptions(decimal: true)
          : keyboard,
      decoration: InputDecoration(
        labelText: label,
        border: const OutlineInputBorder(),
        errorMaxLines: 2,
      ),
      validator: (raw) {
        final value = raw?.trim() ?? '';
        if (value.isEmpty) return optional ? null : 'Enter $label';
        if (value.length > limit) return 'Use at most $limit characters';
        if (amount &&
            (!RegExp(r'^\d{1,10}(\.\d{1,2})?$').hasMatch(value) ||
                double.parse(value) <= 0)) {
          return 'Enter a positive amount with up to two decimals';
        }
        if (key == 'phone_number' && !isValidSignInPhone(value)) {
          return 'Enter a Zambian phone number';
        }
        if (key == 'otp' && !RegExp(r'^\d{6}$').hasMatch(value)) {
          return 'Enter six digits';
        }
        return null;
      },
      onSaved: (s) => values[key] = password ? s! : s!.trim(),
    );
  }

  Widget choice(String key, String label, Map<String, String> options) {
    values.putIfAbsent(key, () => row[key]?.toString() ?? options.keys.first);
    return DropdownButtonFormField<String>(
      key: ValueKey(key),
      initialValue: values[key],
      decoration: InputDecoration(
        labelText: label,
        border: const OutlineInputBorder(),
      ),
      isExpanded: true,
      items: [
        for (final opt in options.entries)
          DropdownMenuItem(value: opt.key, child: Text(opt.value)),
      ],
      onChanged: (s) => setState(() => values[key] = s!),
    );
  }

  Widget date(String label) => OutlinedButton.icon(
        icon: const Icon(Icons.event_outlined),
        label: Text('$label   ${day(selected)}'),
        onPressed: () async {
          final now = DateTime.now();
          final first = task == Task.offer && ready.isAfter(now) ? ready : now;
          final result = await showDatePicker(
            context: context,
            initialDate: selected,
            firstDate: first,
            lastDate: DateTime(first.year + 2, 12, 31),
          );
          if (mounted && result != null) setState(() => selected = result);
        },
      );

  Widget check(String label) => CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        title: Text(label),
        value: consent,
        onChanged: (v) => setState(() => consent = v!),
      );

  List<Widget> fields() {
    switch (task) {
      case Task.signup:
        return otp
            ? [
                Text("Enter the code sent to ${values['phone_number']}."),
                entry(
                  'otp',
                  'Verification code',
                  keyboard: TextInputType.number,
                ),
                TextButton(
                  onPressed: () => setState(() {
                    otp = false;
                    verified = false;
                    values.remove('otp');
                  }),
                  child: const Text('Change details or resend code'),
                ),
              ]
            : [
                entry('full_name', 'Full name'),
                choice('buyer_type', 'Buying as', kinds),
                entry('district', 'District', limit: 80),
                entry(
                  'phone_number',
                  'Phone number',
                  keyboard: TextInputType.phone,
                ),
                entry('password', 'Password'),
                check(
                  'I agree to make deals directly with farmers and share my phone number with farmers I contact.',
                ),
              ];
      case Task.sell:
      case Task.edit:
        return [
          if (task == Task.sell)
            entry('produce_name', 'Produce')
          else
            Text("${row['produce_name']}   ${row['reference_code']}"),
          entry('quantity', 'Quantity', amount: true),
          choice('unit', 'Sell by', units),
          entry('price_zmw', 'Asking price per unit (K)', amount: true),
          date('Ready for collection'),
          entry('location_note', 'Public pickup landmark', limit: 160),
          const Text(
            'Optional map pin visible to signed-in users. Choose a public meeting place.',
          ),
          OutlinedButton.icon(
            icon: const Icon(Icons.pin_drop_outlined),
            label: Text(
              point == null ? 'Choose on map' : 'Change meeting point',
            ),
            onPressed: () async {
              final pin = await Navigator.push<LatLng>(
                context,
                MaterialPageRoute(
                  builder: (_) => PinPicker(pickup: true, initial: point),
                ),
              );
              if (mounted && pin != null) setState(() => point = pin);
            },
          ),
          if (point != null)
            TextButton(
              onPressed: () => setState(() => point = null),
              child: const Text('Remove pin'),
            ),
          entry('description', 'Notes (optional)', optional: true, limit: 300),
          if (task == Task.sell)
            check(
              'Share my phone number with buyers who contact me about this listing.',
            ),
        ];
      case Task.offer:
        return [
          Text(
            "Entire lot of ${row['quantity']} ${row['unit_display']} of ${row['produce_name']}\nAsking K${row['price_zmw']} per ${row['unit_display']}",
          ),
          entry(
            'offer_price',
            "Offer per ${row['unit_display']} (K)",
            amount: true,
          ),
          date('Collection date'),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('I will collect'),
            subtitle: Text(
              collect
                  ? 'No transport charge to the farmer.'
                  : 'Drivers can quote for delivery. The farmer pays the selected fee.',
            ),
            value: collect,
            onChanged: (v) => setState(() => collect = v),
          ),
          if (!collect)
            entry(
              'destination',
              'Delivery landmark visible to drivers',
              limit: 150,
            ),
          entry('message', 'Message (optional)', optional: true, limit: 300),
          const Text(
            'Sending an offer shares your phone number with the farmer.',
          ),
        ];
      case Task.quote:
        return [
          Text(
            "${row['quantity']} ${row['unit']} of ${row['produce']}\n${row['pickup']} to ${row['destination']}\nPickup on ${row['pickup_date']}",
          ),
          entry('fee', 'Total transport fee (K)', amount: true),
          check(
            'I can collect this load on the stated date and have checked road access. If selected, this trip will be assigned to me.',
          ),
        ];
      case Task.rate:
        return [
          choice(
            'score',
            'Rating',
            {for (int i = 5; i > 0; i--) '$i': '$i out of 5'},
          ),
          entry('comment', 'Comment (optional)', optional: true, limit: 300),
        ];
      case Task.report:
        return [
          choice('reason', 'Reason', const {
            'FAKE': 'Misleading listing',
            'UNAVAILABLE': 'Unavailable',
            'WRONG_PRICE': 'Incorrect price or quantity',
            'OFFENSIVE': 'Offensive content',
            'OTHER': 'Other',
          }),
          entry('details', 'Details (optional)', optional: true, limit: 300),
        ];
    }
  }

  Future<void> submit() async {
    if (busy || !form.currentState!.validate()) return;
    form.currentState!.save();
    if ([Task.signup, Task.sell, Task.quote].contains(task) && !consent) {
      setState(() => error = 'Please confirm the agreement to continue.');
      return;
    }
    final api = context.read<FarmerAppController>().api;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final id = row['id'];
      final Data body = {...values};
      String path;
      switch (task) {
        case Task.signup:
          final phone = values['phone_number']!
              .replaceAll(RegExp(r'\s+'), '')
              .replaceFirst(RegExp(r'^(?:\+?260|0)'), '+260');
          if (!otp) {
            final r = await api.post(
              '/api/v1/auth/signup/otp/request/',
              body: {'phone_number': phone, 'password': values['password']},
            );
            if (!r.ok) {
              error = failure(r);
              return;
            }
            values.remove('password');
            otp = true;
            return;
          }
          if (!verified) {
            final r = await api.post(
              '/api/v1/auth/signup/otp/verify/',
              body: {'phone_number': phone, 'otp': values['otp']},
            );
            if (!r.ok) {
              error = failure(r);
              return;
            }
            verified = true;
          }
          body
            ..remove('otp')
            ..remove('password')
            ..addAll({
              'phone_number': phone,
              'accepts_terms': true,
              'share_contact_consent': true,
            });
          path = 'buyers/signup/';
        case Task.sell:
        case Task.edit:
          path = task == Task.edit ? 'listings/$id/' : 'listings/';
          body.addAll({
            'meeting_lat': point?.latitude.toStringAsFixed(6),
            'meeting_lng': point?.longitude.toStringAsFixed(6),
            'available_from': day(selected),
          });
          if (task == Task.sell) body['share_contact_consent'] = true;
        case Task.quote:
          path = 'loads/';
          body['inquiry'] = id;
        case Task.offer:
          path = 'listings/$id/inquire/';
          body['pickup_date'] = day(selected);
          if (collect) body.remove('destination');
        case Task.rate:
          path = 'inquiries/$id/rate/';
        case Task.report:
          path = 'listings/$id/report/';
      }
      if (!mounted) return;
      final response = task == Task.edit
          ? await api.patch('$marketPath$path', body: body)
          : await api.post('$marketPath$path', body: body);
      if (!mounted) return;
      if (response.ok) {
        Navigator.pop(context, true);
      } else {
        error = failure(response);
      }
    } on Exception {
      error =
          'Could not reach Ulimi Connect. Check your connection and try again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(title)),
        body: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Form(
              key: form,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final field in fields())
                    Padding(
                      padding: const EdgeInsets.only(bottom: 16),
                      child: field,
                    ),
                  if (error != null)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Text(
                        error!,
                        style: const TextStyle(
                          color: AgroColors.error,
                        ),
                      ),
                    ),
                  FilledButton(
                    onPressed: busy ? null : submit,
                    child: Text(
                      busy
                          ? 'Please wait…'
                          : switch (task) {
                              Task.signup =>
                                otp ? 'Verify and register' : 'Send code',
                              Task.edit => 'Save changes',
                              Task.sell => 'Publish listing',
                              Task.quote => 'Submit quote',
                              Task.offer => 'Send offer',
                              Task.rate => 'Send rating',
                              Task.report => 'Send report'
                            },
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
}
