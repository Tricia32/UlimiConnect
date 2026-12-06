/// Advisory card — shows disease guidance and MoA emergency contact.
library;
import 'package:flutter/material.dart';

class AdvisoryCard extends StatelessWidget {

  const AdvisoryCard({super.key, required this.advisory});
  final String advisory;

  @override
  Widget build(BuildContext context) => Card(
      color: Colors.blue.shade50,
      elevation: 2,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.info, color: Colors.blue.shade700),
                const SizedBox(width: 8),
                Text(
                  'Advisory',
                  style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.bold,
                    color: Colors.blue.shade900,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Text(
              advisory,
              style: TextStyle(
                fontSize: 14,
                height: 1.5,
                color: Colors.blue.shade900,
              ),
            ),
          ],
        ),
      ),
    );
}
