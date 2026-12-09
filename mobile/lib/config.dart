// Set at build time:  flutter build apk --dart-define=API_URL=https://leads.example.com
const apiUrl = String.fromEnvironment('API_URL', defaultValue: 'http://10.0.2.2:8000');

const statuses = {
  'new': 'New',
  'contacted': 'Contacted',
  'interested': 'Interested',
  'site_visit': 'Site visit scheduled',
  'negotiation': 'Negotiation',
  'won': 'Won',
  'lost': 'Lost',
  'unreachable': 'Unreachable',
};
