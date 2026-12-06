"""
Management command to populate district codes for Zambian districts.
"""
from django.core.management.base import BaseCommand
from apps.farmers.models import District


class Command(BaseCommand):
    help = 'Populate 3-letter district codes for all districts in Zambia'

    # Common Zambian districts with their 3-letter codes
    DISTRICT_CODES = {
        # Lusaka Province
        'Lusaka': 'LUS',
        'Kafue': 'KAF',
        'Chilanga': 'CHL',
        'Chongwe': 'CHW',
        
        # Copperbelt Province
        'Ndola': 'NDO',
        'Kitwe': 'KIT',
        'Mufulira': 'MUF',
        'Luanshya': 'LUA',
        'Chingola': 'CHG',
        'Kalulushi': 'KAL',
        'Chililabombwe': 'CLB',
        
        # Southern Province
        'Livingstone': 'LIV',
        'Choma': 'CHO',
        'Mazabuka': 'MAZ',
        'Monze': 'MON',
        'Kalomo': 'KLM',
        'Namwala': 'NAM',
        'Sinazongwe': 'SIN',
        
        # Eastern Province
        'Chipata': 'CHI',
        'Lundazi': 'LUN',
        'Petauke': 'PET',
        'Katete': 'KAT',
        'Chadiza': 'CHA',
        
        # Northern Province
        'Kasama': 'KAS',
        'Mbala': 'MBA',
        'Mpika': 'MPI',
        'Mporokoso': 'MPO',
        'Luwingu': 'LUW',
        'Nakonde': 'NAK',
        
        # Luapula Province
        'Mansa': 'MAN',
        'Kawambwa': 'KAW',
        'Nchelenge': 'NCH',
        'Mwense': 'MWE',
        'Samfya': 'SAM',
        
        # Western Province
        'Mongu': 'MOG',
        'Senanga': 'SEN',
        'Kalabo': 'KLB',
        'Sesheke': 'SES',
        'Kaoma': 'KAO',
        'Lukulu': 'LUK',
        
        # North-Western Province
        'Solwezi': 'SOL',
        'Mwinilunga': 'MWI',
        'Kabompo': 'KBO',
        'Zambezi': 'ZAM',
        'Kasempa': 'KSM',
        
        # Central Province
        'Kabwe': 'KAB',
        'Mkushi': 'MKU',
        'Serenje': 'SER',
        'Kapiri Mposhi': 'KMP',
        'Mumbwa': 'MUM',
        'Chibombo': 'CBO',
        
        # Muchinga Province
        'Chinsali': 'CHS',
        'Isoka': 'ISO',
        'Nakonde': 'NKD',
        'Mpika': 'MPK',
        'Shiwang\'andu': 'SHI',
    }

    def handle(self, *args, **options):
        updated_count = 0
        skipped_count = 0
        
        self.stdout.write('Populating district codes...')
        
        for district_name, code in self.DISTRICT_CODES.items():
            # Try to find district by name (case-insensitive)
            districts = District.objects.filter(name__iexact=district_name)
            
            for district in districts:
                if not district.code:
                    district.code = code
                    district.save(update_fields=['code'])
                    updated_count += 1
                    self.stdout.write(
                        self.style.SUCCESS(f'✓ Updated {district.name} → {code}')
                    )
                else:
                    skipped_count += 1
                    self.stdout.write(
                        self.style.WARNING(f'- Skipped {district.name} (already has code: {district.code})')
                    )
        
        # Handle districts without codes (generate from name)
        unassigned = District.objects.filter(code__in=['', None])
        for district in unassigned:
            # Generate 3-letter code from district name
            code = district.name[:3].upper().replace(' ', '')
            
            # Ensure uniqueness
            base_code = code
            counter = 1
            while District.objects.filter(code=code).exists():
                code = f'{base_code[:2]}{counter}'
                counter += 1
            
            district.code = code
            district.save(update_fields=['code'])
            updated_count += 1
            self.stdout.write(
                self.style.SUCCESS(f'✓ Generated {district.name} → {code}')
            )
        
        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS(
            f'District code population complete: '
            f'{updated_count} updated, {skipped_count} skipped'
        ))
