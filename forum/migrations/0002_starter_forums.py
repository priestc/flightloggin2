from django.db import migrations

STARTER = [
    ('FlightLoggin\'', [
        ('Announcements', 'News about the site.', True),
        ('Questions & Help', 'How do I...? Ask about using FlightLoggin\'.', False),
        ('Feature Requests & Bugs', 'Ideas for the site, and things that don\'t work right.', False),
    ]),
    ('Flying', [
        ('General Aviation', 'Hangar talk: aircraft, trips, and anything else about flying.', False),
        ('Flight Training & Checkrides', 'Students, instructors, ratings and checkrides.', False),
    ]),
    ('Off Topic', [
        ('The Lounge', 'Everything else.', False),
    ]),
]


def create(apps, schema_editor):
    Category = apps.get_model('forum', 'Category')
    Forum = apps.get_model('forum', 'Forum')
    if Category.objects.exists():
        return
    for c_order, (name, forums) in enumerate(STARTER):
        category = Category.objects.create(name=name, order=c_order)
        for f_order, (fname, desc, staff_only) in enumerate(forums):
            Forum.objects.create(category=category, name=fname, description=desc,
                                 order=f_order, staff_only_topics=staff_only)


class Migration(migrations.Migration):
    dependencies = [('forum', '0001_initial')]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
