from datetime import timedelta

from django.core import mail
from django.utils import timezone
from django.test import TestCase
from django.urls import reverse

from events.models import Event, Shift, ShiftSignup, Zone, Waitlist
from volunteers.models import (
    Coupon,
    CouponClaim,
    VolunteerProfile,
    VolunteerSkill,
    VolunteerTeam,
)

from .models import User


class PortalAuthenticationTests(TestCase):
    def setUp(self):
        self.volunteer = User.objects.create_user(
            username='volunteer',
            email='volunteer@example.com',
            password='HorsesRunUnderStars934!',
            role=User.Role.VOLUNTEER,
        )
        self.admin = User.objects.create_user(
            username='administrator',
            email='admin@example.com',
            password='HorsesRunUnderStars934!',
            role=User.Role.ADMIN,
            is_staff=True,
        )

    def test_volunteer_can_sign_in_and_reaches_dashboard(self):
        response = self.client.post(reverse('volunteer-login'), {
            'username': 'volunteer',
            'password': 'HorsesRunUnderStars934!',
        })

        self.assertRedirects(response, reverse('volunteer-dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.volunteer.pk)

    def test_admin_can_sign_in_and_reaches_django_admin(self):
        response = self.client.post(reverse('administrator-login'), {
            'username': 'administrator',
            'password': 'HorsesRunUnderStars934!',
        })

        self.assertRedirects(response, reverse('admin:index'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.admin.pk)

    def test_each_portal_rejects_the_other_role(self):
        volunteer_response = self.client.post(reverse('administrator-login'), {
            'username': 'volunteer',
            'password': 'HorsesRunUnderStars934!',
        })
        self.client.post(reverse('logout'))
        admin_response = self.client.post(reverse('volunteer-login'), {
            'username': 'administrator',
            'password': 'HorsesRunUnderStars934!',
        })

        self.assertEqual(volunteer_response.status_code, 200)
        self.assertContains(volunteer_response, 'not valid for this sign-in portal')
        self.assertEqual(admin_response.status_code, 200)
        self.assertContains(admin_response, 'not valid for this sign-in portal')

    def test_volunteer_registration_creates_profile_and_signs_in(self):
        response = self.client.post(reverse('volunteer-register'), {
            'username': 'new-volunteer',
            'first_name': 'New',
            'last_name': 'Volunteer',
            'email': 'new-volunteer@example.com',
            'password1': 'HorsesRunUnderStars934!',
            'password2': 'HorsesRunUnderStars934!',
        })

        self.assertRedirects(response, reverse('volunteer-dashboard'))
        user = User.objects.get(username='new-volunteer')
        self.assertEqual(user.role, User.Role.VOLUNTEER)
        self.assertTrue(VolunteerProfile.objects.filter(user=user).exists())
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_volunteer_dashboard_requires_authentication(self):
        response = self.client.get(reverse('volunteer-dashboard'))

        self.assertRedirects(
            response,
            f"{reverse('volunteer-login')}?next={reverse('volunteer-dashboard')}",
        )

    def test_superuser_can_open_add_and_change_pages_in_admin(self):
        admin_user = User.objects.create_superuser(
            username='root-admin',
            email='root@example.com',
            password='HorsesRunUnderStars934!',
        )
        self.client.force_login(admin_user)

        pages = (
            reverse('admin:accounts_user_add'),
            reverse('admin:accounts_user_change', args=(self.volunteer.pk,)),
            reverse('admin:auth_group_add'),
            reverse('admin:events_event_add'),
        )
        for page in pages:
            with self.subTest(page=page):
                self.assertEqual(self.client.get(page).status_code, 200)

    def test_admin_can_create_volunteer_from_user_admin(self):
        admin_user = User.objects.create_superuser(
            username='root-admin',
            email='root@example.com',
            password='HorsesRunUnderStars934!',
        )
        self.client.force_login(admin_user)

        response = self.client.post(reverse('admin:accounts_user_add'), {
            'username': 'admin-added-volunteer',
            'email': 'added@example.com',
            'usable_password': 'true',
            'password1': 'HorsesRunUnderStars934!',
            'password2': 'HorsesRunUnderStars934!',
            'role': User.Role.VOLUNTEER,
            '_save': 'Save',
        })

        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username='admin-added-volunteer').exists())

    def test_volunteer_can_request_a_shift_and_see_it_on_dashboard(self):
        shift = self.create_shift()
        self.client.force_login(self.volunteer)

        response = self.client.post(reverse('signup-for-shift', args=(shift.pk,)))

        self.assertRedirects(response, reverse('volunteer-opportunities'))
        self.assertTrue(ShiftSignup.objects.filter(
            volunteer__user=self.volunteer,
            shift=shift,
            status='PENDING',
        ).exists())
        dashboard = self.client.get(reverse('volunteer-dashboard'))
        self.assertContains(dashboard, 'Community garden day')

    def test_full_shift_adds_volunteer_to_waitlist(self):
        shift = self.create_shift(capacity=1)
        other_volunteer = User.objects.create_user(
            username='already-booked',
            password='HorsesRunUnderStars934!',
            role=User.Role.VOLUNTEER,
        )
        other_profile = VolunteerProfile.objects.create(user=other_volunteer)
        ShiftSignup.objects.create(
            volunteer=other_profile,
            shift=shift,
            status='APPROVED',
        )
        self.client.force_login(self.volunteer)

        response = self.client.post(reverse('signup-for-shift', args=(shift.pk,)))

        self.assertRedirects(response, reverse('volunteer-opportunities'))
        self.assertTrue(Waitlist.objects.filter(
            volunteer__user=self.volunteer,
            shift=shift,
            position=1,
        ).exists())

    def test_volunteer_can_search_opportunities(self):
        shift = self.create_shift()
        self.client.force_login(self.volunteer)

        response = self.client.get(reverse('volunteer-opportunities'), {'q': 'garden'})

        self.assertContains(response, 'Community garden day')
        self.assertNotContains(response, 'Try another search')
        self.assertContains(response, 'id="opportunity-suggestions"')
        self.assertContains(response, 'value="Garden team"')

        profile = VolunteerProfile.objects.get(user=self.volunteer)
        skill = VolunteerSkill.objects.create(volunteer=profile, name='First aid')
        shift.required_skills.add(skill)
        skills_response = self.client.get(
            reverse('volunteer-opportunities'),
            {'q': 'First aid'},
        )
        self.assertContains(skills_response, 'Community garden day')

    def test_password_reset_request_sends_a_reset_link(self):
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.post(reverse('password_reset'), {
                'email': self.volunteer.email,
            })

        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('reset/', mail.outbox[0].body)
        reset_path = mail.outbox[0].body.split('http://testserver', 1)[1].splitlines()[0]
        reset_response = self.client.get(reset_path, follow=True)
        self.assertEqual(reset_response.status_code, 200)

        self.client.post(reset_response.request['PATH_INFO'], {
            'new_password1': 'OrbitingMangoViolet2026!',
            'new_password2': 'OrbitingMangoViolet2026!',
        })
        self.volunteer.refresh_from_db()
        self.assertTrue(self.volunteer.check_password('OrbitingMangoViolet2026!'))

    def test_login_has_password_visibility_and_reset_controls(self):
        response = self.client.get(reverse('volunteer-login'))

        self.assertContains(response, 'Show password')
        self.assertContains(response, 'Forgot your password?')

    def test_volunteer_can_claim_a_coupon_once(self):
        coupon = Coupon.objects.create(
            code='THANKYOU',
            title='Cafe thank-you',
            benefit='10% off',
            valid_until=timezone.localdate() + timedelta(days=10),
        )
        self.client.force_login(self.volunteer)

        first_response = self.client.post(
            reverse('claim-coupon', args=(coupon.pk,))
        )
        second_response = self.client.post(
            reverse('claim-coupon', args=(coupon.pk,))
        )

        self.assertRedirects(first_response, reverse('volunteer-coupons'))
        self.assertRedirects(second_response, reverse('volunteer-coupons'))
        self.assertEqual(
            CouponClaim.objects.filter(volunteer=self.volunteer, coupon=coupon).count(),
            1,
        )
        self.assertContains(self.client.get(reverse('volunteer-coupons')), 'THANKYOU')

    def test_volunteer_can_see_community_team_members(self):
        profile = VolunteerProfile.objects.create(user=self.volunteer)
        team = VolunteerTeam.objects.create(
            name='Garden Crew',
            description='Grow together.',
        )
        team.members.add(profile)
        self.client.force_login(self.volunteer)

        response = self.client.get(reverse('volunteer-teams'))

        self.assertContains(response, 'Garden Crew')
        self.assertContains(response, 'Grow together.')
        self.assertContains(response, '1 TEAM MEMBERS')

    def test_volunteer_profile_editor_loads(self):
        self.client.force_login(self.volunteer)

        response = self.client.get(reverse('volunteer-profile'))

        self.assertContains(response, 'Build your volunteer profile')
        self.assertContains(response, 'skills or interests separated by commas')

    def test_volunteer_can_update_bio_and_skills(self):
        profile = VolunteerProfile.objects.create(user=self.volunteer)
        self.client.force_login(self.volunteer)

        response = self.client.post(reverse('volunteer-profile'), {
            'bio': 'I enjoy helping outdoors.',
            'skills': 'Gardening, Tutoring, gardening',
        })

        self.assertRedirects(response, reverse('volunteer-dashboard'))
        profile.refresh_from_db()
        self.assertEqual(profile.bio, 'I enjoy helping outdoors.')
        self.assertSetEqual(
            set(profile.skills.values_list('name', flat=True)),
            {'Gardening', 'Tutoring'},
        )

    def create_shift(self, capacity=3):
        organizer = User.objects.create_user(
            username='event-organizer',
            password='HorsesRunUnderStars934!',
            role=User.Role.ORGANIZER,
        )
        start = timezone.now() + timedelta(days=2)
        event = Event.objects.create(
            organizer=organizer,
            name='Community garden day',
            description='Help prepare the neighborhood garden for spring.',
            start_date=start.date(),
            end_date=(start + timedelta(days=1)).date(),
            location='North garden',
        )
        zone = Zone.objects.create(event=event, name='Garden team')
        return Shift.objects.create(
            zone=zone,
            start=start,
            end=start + timedelta(hours=2),
            capacity=capacity,
        )
