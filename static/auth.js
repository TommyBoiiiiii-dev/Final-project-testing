const authForm = document.querySelector('[data-auth-form]');

let phoneCountries = [];

const registrationSignOut = document.querySelector('[data-registration-sign-out]');

if (registrationSignOut) {
  registrationSignOut.addEventListener('click', async () => {
    registrationSignOut.disabled = true;
    try {
      await apiRequest('/api/logout', { method: 'POST' });
      window.location.assign(registrationSignOut.dataset.loginPath);
    } catch (error) {
      registrationSignOut.disabled = false;
      window.alert(error.message || 'The server could not be reached.');
    }
  });
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
  return data;
}

async function populatePhoneCountries(select) {
  const response = await fetch('/static/phone-countries.json');
  if (!response.ok) throw new Error('Could not load the country list.');
  phoneCountries = await response.json();
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Select your country or region';
  placeholder.disabled = true;
  placeholder.selected = true;
  select.replaceChildren(placeholder);

  for (const country of phoneCountries) {
    const option = document.createElement('option');
    option.value = `${country.countryCode}|${country.dialCode}`;
    option.textContent = `${country.name} (${country.dialCode})`;
    select.append(option);
  }
}

function getStoredPhone(profile) {
  let countryCode = profile.mobile_country;
  let dialCode = profile.mobile_country_code;
  let number = profile.mobile_number;

  if (number.startsWith('+')) {
    const match = phoneCountries
      .filter((country) => number.startsWith(country.dialCode))
      .sort((left, right) => right.dialCode.length - left.dialCode.length)[0];
    if (match) {
      countryCode = match.countryCode;
      dialCode = match.dialCode;
      number = number.slice(match.dialCode.length);
    }
  }

  return { countryCode, dialCode, number };
}

const homePage = document.querySelector('[data-home-page]');

if (homePage) {
  fetch('/api/me')
    .then(async (response) => {
      if (response.status === 401) return;
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not load your account.');
      const user = data.user;
      const dashboardLink = homePage.querySelector('[data-home-dashboard]');
      homePage.querySelector('[data-home-username]').textContent = user.username;
      dashboardLink.href =
        user.role === 'instructor' ? '/instructor/dashboard' : '/student/dashboard';
      dashboardLink.textContent =
        user.role === 'instructor' ? 'Continue to instructor portal' : 'Continue to student portal';
      homePage.querySelector('[data-home-intro]').textContent =
        'You are signed in. Continue to your portal.';
      homePage.querySelector('[data-home-portals]').hidden = true;
      homePage.querySelector('[data-home-account]').hidden = false;
    })
    .catch((error) => {
      homePage.querySelector('[data-home-status]').textContent =
        error.message || 'Could not load your account.';
    });
}

if ('serviceWorker' in navigator && window.isSecureContext) {
  navigator.serviceWorker.register('/service-worker.js').catch((error) => {
    console.error('Could not register the app service worker:', error);
  });
}

if (authForm) {
  const message = authForm.querySelector('.form-message');
  const submitButton = authForm.querySelector('button[type="submit"]');

  authForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const isRegistration = ['/api/students', '/api/instructors'].includes(
      authForm.dataset.endpoint,
    );
    message.textContent = isRegistration ? 'Creating your account...' : 'Signing in...';
    submitButton.disabled = true;
    const formData = new FormData(authForm);
    const payload = Object.fromEntries(formData.entries());
    payload.username = payload.username.trim();
    payload.also_student = formData.has('also_student');

    try {
      await apiRequest(authForm.dataset.endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      window.location.assign(authForm.dataset.redirect);
    } catch (error) {
      message.textContent = error.message || 'The server could not be reached.';
      submitButton.disabled = false;
    }
  });
}

function addClubCard(container, heading, detail) {
  const card = document.createElement('article');
  card.className = 'club-card';
  const title = document.createElement('h3');
  title.textContent = heading;
  const description = document.createElement('p');
  description.textContent = detail;
  card.append(title, description);
  container.append(card);
}

async function loadStudentClubs() {
  const clubList = document.querySelector('[data-student-clubs]');
  const message = document.querySelector('[data-club-message]');
  try {
    const data = await apiRequest('/api/student/clubs');
    clubList.replaceChildren();
    if (!data.clubs.length) {
      const emptyState = document.createElement('p');
      emptyState.className = 'empty-state';
      emptyState.textContent = 'You have not joined a club yet.';
      clubList.append(emptyState);
      return;
    }
    for (const club of data.clubs) {
      addClubCard(
        clubList,
        club.name,
        `Instructor: ${club.instructor_username} · Club ID: ${club.id}`,
      );
    }
  } catch (error) {
    message.textContent = error.message || 'Could not load your clubs.';
  }
}

async function loadInstructorClub() {
  const createForm = document.querySelector('[data-create-club]');
  const clubDetails = document.querySelector('[data-instructor-club]');
  const message = document.querySelector('[data-club-message]');
  try {
    const data = await apiRequest('/api/instructor/club');
    if (!data.club) {
      createForm.hidden = false;
      clubDetails.hidden = true;
      return;
    }
    createForm.hidden = true;
    clubDetails.hidden = false;
    clubDetails.querySelector('[data-club-id]').textContent = data.club.id;
    clubDetails.querySelector('[data-club-name]').textContent = data.club.name;
    clubDetails.querySelector('[data-invite-code]').textContent = data.club.invite_code;
    const members = clubDetails.querySelector('[data-club-members]');
    members.replaceChildren();
    if (!data.club.members.length) {
      const emptyState = document.createElement('p');
      emptyState.className = 'empty-state';
      emptyState.textContent = 'No students have joined yet.';
      members.append(emptyState);
      return;
    }
    for (const member of data.club.members) {
      addClubCard(members, member.username, `Student ID: ${member.id}`);
    }
  } catch (error) {
    message.textContent = error.message || 'Could not load your club.';
  }
}

function configureRoleSwitch(container, user) {
  const button = container.querySelector('[data-switch-role]');
  if (!button || !user.roles.includes(button.dataset.switchRole)) return;
  button.hidden = false;
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      await apiRequest('/api/switch-role', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role: button.dataset.switchRole }),
      });
      window.location.assign(
        button.dataset.switchRole === 'instructor'
          ? '/instructor/dashboard'
          : '/student/dashboard',
      );
    } catch (error) {
      window.alert(error.message || 'Could not switch views.');
      button.disabled = false;
    }
  });
}

function renderStudentProfile(profile, summary) {
  summary.replaceChildren();
  const details = [
    `Age: ${profile.age}`,
    `Height: ${profile.height_cm} cm`,
    `Weight: ${profile.weight_kg} kg`,
    `Email: ${profile.email}`,
    `Mobile: ${profile.mobile_country_code} ${profile.mobile_number}`,
  ];
  for (const detail of details) {
    const paragraph = document.createElement('p');
    paragraph.className = 'profile-detail';
    paragraph.textContent = detail;
    summary.append(paragraph);
  }
}

async function loadStudentProfile() {
  const profilePage = document.querySelector('[data-student-profile-page]');
  const profileForm = document.querySelector('[data-profile-form]');
  const summary = document.querySelector('[data-profile-summary]');
  const pageMessage = document.querySelector('[data-profile-message]');

  try {
    const data = await apiRequest('/api/student/profile');
    const profile = data.profile;
    if (profileForm) {
      for (const field of ['height_cm', 'weight_kg', 'date_of_birth', 'email']) {
        profileForm.elements.namedItem(field).value = profile ? profile[field] : '';
      }
      const countrySelect = profileForm.elements.namedItem('mobile_country');
      const phoneInput = profileForm.elements.namedItem('mobile_number');
      if (profile) {
        const phone = getStoredPhone(profile);
        countrySelect.value = `${phone.countryCode}|${phone.dialCode}`;
        phoneInput.value = phone.number;
      } else {
        countrySelect.value = '';
        phoneInput.value = '';
      }
      const ageMessage = profileForm.querySelector('[data-profile-age]');
      ageMessage.textContent = profile ? `Your age: ${profile.age}` : '';
      profileForm.elements.namedItem('notifications_opt_in').checked =
        Boolean(profile && profile.notifications_opt_in);
    }
    if (summary) {
      if (profile) renderStudentProfile(profile, summary);
      else summary.innerHTML = '<p class="empty-state">Complete your profile to get started.</p>';
    }
    return profile;
  } catch (error) {
    if (pageMessage) pageMessage.textContent = error.message || 'Could not load your profile.';
    if (summary) summary.textContent = error.message || 'Could not load your profile.';
    return null;
  }
}

const profilePage = document.querySelector('[data-student-profile-page]');

if (profilePage) {
  const loginPath = '/student/login';
  const profileForm = profilePage.querySelector('[data-profile-form]');
  const profileMessage = profilePage.querySelector('[data-profile-message]');

  fetch('/api/me')
    .then(async (response) => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Please sign in.');
      configureRoleSwitch(profilePage, data.user);
      await populatePhoneCountries(profileForm.elements.namedItem('mobile_country'));
      await loadStudentProfile();
    })
    .catch(() => window.location.assign(loginPath));

  profileForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitButton = profileForm.querySelector('button[type="submit"]');
    const formData = new FormData(profileForm);
    const payload = Object.fromEntries(formData.entries());
    const selectedCountry = phoneCountries.find(
      (country) =>
        `${country.countryCode}|${country.dialCode}` === payload.mobile_country,
    );
    if (selectedCountry) {
      payload.mobile_country = selectedCountry.countryCode;
      payload.mobile_country_code = selectedCountry.dialCode;
    }
    payload.notifications_opt_in = formData.has('notifications_opt_in');
    profileMessage.textContent = 'Saving your profile...';
    submitButton.disabled = true;
    try {
      if (!selectedCountry) throw new Error('Select your country or region.');
      await apiRequest('/api/student/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      await loadStudentProfile();
      profileMessage.textContent = 'Profile saved successfully.';
    } catch (error) {
      profileMessage.textContent = error.message || 'Could not save your profile.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const notificationsForm = document.querySelector('[data-notifications-form]');

if (notificationsForm) {
  const message = notificationsForm.querySelector('[data-notifications-message]');
  notificationsForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const checkbox = notificationsForm.elements.namedItem('notifications_opt_in');
    const submitButton = notificationsForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    message.textContent = 'Saving your preference...';
    try {
      await apiRequest('/api/student/notifications', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ notifications_opt_in: checkbox.checked }),
      });
      message.textContent = 'Notification preference saved.';
    } catch (error) {
      message.textContent = error.message || 'Could not save your preference.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const joinClubForm = document.querySelector('[data-join-club]');

if (joinClubForm) {
  const message = joinClubForm.querySelector('[data-club-message]');
  const submitButton = joinClubForm.querySelector('button[type="submit"]');
  joinClubForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    message.textContent = 'Joining club...';
    submitButton.disabled = true;
    const inviteCode = new FormData(joinClubForm).get('invite_code');
    try {
      const data = await apiRequest('/api/student/clubs/join', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ invite_code: inviteCode }),
      });
      joinClubForm.reset();
      message.textContent = `You joined ${data.club.name}.`;
      await loadStudentClubs();
    } catch (error) {
      message.textContent = error.message || 'Could not join this club.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const createClubForm = document.querySelector('[data-create-club]');

if (createClubForm) {
  const message = createClubForm.querySelector('[data-club-message]');
  const submitButton = createClubForm.querySelector('button[type="submit"]');
  createClubForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    message.textContent = 'Setting up your club...';
    submitButton.disabled = true;
    const name = new FormData(createClubForm).get('name');
    try {
      await apiRequest('/api/instructor/club', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      });
      message.textContent = 'Your club is ready. Share its invite code with students.';
      await loadInstructorClub();
    } catch (error) {
      message.textContent = error.message || 'Could not create your club.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const dashboard = document.querySelector('[data-dashboard]');

if (dashboard) {
  const role = dashboard.dataset.dashboard;
  const loginPath = role === 'instructor' ? '/instructor/login' : '/student/login';

  fetch('/api/me')
    .then(async (response) => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Please sign in.');
      if (data.user.role !== role) {
        window.location.assign(data.user.role === 'instructor' ? '/instructor/dashboard' : '/student/dashboard');
        return;
      }
      configureRoleSwitch(dashboard, data.user);
      dashboard.querySelector('[data-username]').textContent = data.user.username;
      dashboard.querySelector('[data-user-id]').textContent = data.user.id;
      if (role === 'instructor') await loadInstructorClub();
      else {
        const profile = await loadStudentProfile();
        const notificationsForm = document.querySelector('[data-notifications-form]');
        if (notificationsForm && profile) {
          notificationsForm.elements.namedItem('notifications_opt_in').checked =
            profile.notifications_opt_in;
        }
        await loadStudentClubs();
      }
    })
    .catch(() => window.location.assign(loginPath));

  dashboard.querySelector('[data-sign-out]').addEventListener('click', async () => {
    try {
      await apiRequest('/api/logout', { method: 'POST' });
      window.location.assign(loginPath);
    } catch (error) {
      window.alert(error.message || 'The server could not be reached.');
    }
  });
}
