import random
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from communities.models import Community
from events.models import Event
from profiles.models import Profile
from questionnaire.models import Question, QuestionResponse


DEMO_STUDENTS = [
    ('Aarav', 'Sharma', 'aarav.demo@campusconnect.local', 'Computer Science', 'AI, Coding, Hackathons'),
    ('Priya', 'Nair', 'priya.demo@campusconnect.local', 'Data Science', 'AI, Research, Design'),
    ('Rohan', 'Mehta', 'rohan.demo@campusconnect.local', 'Business Analytics', 'Startups, Coding, Sports'),
    ('Ishita', 'Patel', 'ishita.demo@campusconnect.local', 'Information Technology', 'Cloud, Open Source, Photography'),
    ('Kabir', 'Khan', 'kabir.demo@campusconnect.local', 'Software Engineering', 'Coding, Web platforms, Music'),
]

FIRST_NAMES = (
    'Aanya', 'Aditya', 'Anika', 'Arjun', 'Diya', 'Ira', 'Kavya', 'Mira',
    'Neel', 'Nikhil', 'Riya', 'Sana', 'Tara', 'Vihaan', 'Zoya',
)
LAST_NAMES = (
    'Agarwal', 'Bose', 'Das', 'Gupta', 'Iyer', 'Joshi', 'Kapoor', 'Menon',
    'Rao', 'Reddy', 'Shah', 'Singh', 'Sinha', 'Verma', 'Yadav',
)
MAJORS = (
    'Computer Science', 'Data Science', 'Business Analytics',
    'Information Technology', 'Software Engineering', 'Product Design',
    'Electrical Engineering', 'Psychology',
)
INTERESTS = (
    'AI, Coding, Hackathons', 'AI, Research, Design',
    'Startups, Coding, Sports', 'Cloud, Open Source, Photography',
    'Coding, Web platforms, Music', 'Reading, Music, Volunteering',
    'Design, Film, Travel', 'Robotics, Gaming, Basketball',
    'Entrepreneurship, Writing, Fitness', 'Science, Art, Hiking',
)
UNIVERSITIES = (
    'Campus Connect University', 'Northstar University',
    'Riverside Institute', 'Greenfield College',
)
CITIES = ('Bengaluru', 'Hyderabad', 'Pune', 'Chennai', 'Mumbai', 'Delhi')
LANGUAGES = ('English, Hindi', 'English, Tamil', 'English, Telugu', 'English, Marathi')

COMMUNITIES = [
    ('AI & Machine Learning', 'Learn, experiment and share practical AI projects.', 'Technology'),
    ('Campus Founders', 'A friendly space for students building their first startup.', 'Entrepreneurship'),
    ('Design Thinkers', 'Exchange ideas about UX, product design and creative problem solving.', 'Design'),
    ('Open Source Circle', 'Find contributors and collaborators for meaningful open source work.', 'Technology'),
    ('Weekend Sports Club', 'Meet students who enjoy staying active and trying new sports.', 'Lifestyle'),
]

EVENTS = [
    ('Campus Hack Night', 'Build a useful project with a small team in one evening.', 'Innovation Lab'),
    ('AI Career Q&A', 'Ask industry mentors about careers in artificial intelligence.', 'Main Auditorium'),
    ('Design Sprint Workshop', 'Practice turning a student problem into a tested product idea.', 'Design Studio'),
    ('Open Source Contribution Day', 'Make your first contribution with support from experienced students.', 'Computer Lab 2'),
    ('Inter-college Sports Meetup', 'An informal afternoon of games and new connections.', 'University Ground'),
]


class Command(BaseCommand):
    help = 'Create synthetic demo communities, events, and matching profiles.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            help='Email of the local user who should be added to demo communities and events.',
        )
        parser.add_argument(
            '--count',
            type=int,
            default=20,
            help='Number of synthetic matching profiles to create (default: 20).',
        )
        parser.add_argument(
            '--seed',
            type=int,
            default=2026,
            help='Random seed to make generated profile data repeatable (default: 2026).',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options['count'] < 1:
            raise CommandError('--count must be a positive integer.')
        owner = self._get_owner(options.get('email'))
        demo_users = self._seed_students(options['count'], random.Random(options['seed']))
        all_members = [user for user in [owner, *demo_users] if user]

        for name, description, category in COMMUNITIES:
            community, _ = Community.objects.update_or_create(
                name=name,
                defaults={'description': description, 'category': category},
            )
            community.members.add(*all_members)

        start = timezone.now().replace(minute=0, second=0, microsecond=0)
        for index, (title, description, location) in enumerate(EVENTS, start=1):
            event, _ = Event.objects.update_or_create(
                title=title,
                defaults={
                    'description': description,
                    'start': start + timedelta(days=index * 2),
                    'location': location,
                },
            )
            event.attendees.add(*all_members)

        self.stdout.write(self.style.SUCCESS(
            f'Created demo data: {len(COMMUNITIES)} communities, '
            f'{len(EVENTS)} events, and {len(demo_users)} matching profiles.'
        ))
        self.stdout.write('Demo users are clearly labeled and have no usable login password.')
        if owner and not getattr(owner, 'profile', None):
            self.stdout.write('Complete your profile and questionnaire to see demo matches on Home.')

    def _get_owner(self, email):
        if email:
            return User.objects.filter(email=email, is_demo=False).first()
        return User.objects.filter(is_demo=False).order_by('created_at').first()

    def _seed_students(self, count, rng):
        questions = list(Question.objects.filter(is_active=True).prefetch_related('options'))
        students = []
        for index in range(count):
            first_name, last_name, email, major, interests = self._student_data(index, rng)
            student = User.objects.filter(email=email).first()
            if student and not student.is_demo:
                raise CommandError(
                    f'{email} belongs to a non-demo account; refusing to overwrite it.'
                )
            if student is None:
                student = User(email=email)
            student.first_name = first_name
            student.last_name = last_name
            student.is_demo = True
            student.is_active = True
            student.set_unusable_password()
            student.save()
            profile, _ = Profile.objects.get_or_create(user=student)
            profile.university = rng.choice(UNIVERSITIES)
            profile.major = major
            profile.year = rng.choice(('1st Year', '2nd Year', '3rd Year', '4th Year'))
            profile.age = rng.randint(18, 25)
            profile.city = rng.choice(CITIES)
            profile.languages = rng.choice(LANGUAGES)
            profile.interests = interests
            profile.bio = (
                f'{first_name} is a sample student profile for exploring '
                'Campus Connect matching.'
            )
            profile.is_public = True
            required_questions = [question for question in questions if question.is_required]
            profile.questionnaire_completed = bool(required_questions)
            profile.save()
            self._create_random_responses(student, questions, rng)
            students.append(student)
        return students

    @staticmethod
    def _student_data(index, rng):
        if index < len(DEMO_STUDENTS):
            return DEMO_STUDENTS[index]
        first_name = rng.choice(FIRST_NAMES)
        last_name = rng.choice(LAST_NAMES)
        return (
            first_name,
            last_name,
            f'demo.student.{index + 1:04d}@campusconnect.invalid',
            rng.choice(MAJORS),
            rng.choice(INTERESTS),
        )

    @staticmethod
    def _create_random_responses(student, questions, rng):
        for question in questions:
            options = [option for option in question.options.all() if option.is_active]
            if options:
                if question.question_type == 'MULTIPLE_CHOICE' and len(options) > 1:
                    selected = rng.sample(options, rng.randint(1, min(3, len(options))))
                else:
                    selected = [rng.choice(options)]
                value = ','.join(option.option_value for option in selected)
            elif question.question_type == 'YES_NO':
                selected = []
                value = rng.choice(('yes', 'no'))
            elif question.question_type == 'SCALE':
                selected = []
                value = str(rng.randint(1, 5))
            else:
                selected = []
                value = rng.choice(('Often', 'Sometimes', 'It depends'))
            response, _ = QuestionResponse.objects.update_or_create(
                user=student,
                question=question,
                defaults={
                    'value': value,
                    'other_text': '',
                    'importance': rng.choice(QuestionResponse.Importance.values),
                },
            )
            response.selected_options.set(selected)
