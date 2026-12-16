async function handleConfirm(e) {
    e.preventDefault();
    const btn = e.target.querySelector('button[type="submit"]');
    const code = document.getElementById('confirm-code').value.trim();
    if (!pendingEmail) return showToast('שגיאה: חסר אימייל לאימות', 'error');

    if (btn) btn.disabled = true;
    const cognitoUser = new AmazonCognitoIdentity.CognitoUser({
        Username: pendingEmail,
        Pool: userPool
    });

    cognitoUser.confirmRegistration(code, true, function(err, result) {
        if (btn) btn.disabled = false;
        if (err) {
            const msg = err.message || JSON.stringify(err);
            // If double-clicked and already confirmed, treat as success
            if (msg.includes('Current status is CONFIRMED')) {
                showToast('החשבון כבר אומת! ניתן להתחבר כעת.', 'success');
                document.getElementById('confirm-section').classList.add('hidden');
                document.getElementById('register-form').classList.remove('hidden');
                switchAuthTab('login');
                document.getElementById('login-email').value = pendingEmail;
                return;
            }
            showToast(msg, 'error');
            return;
        }
        showToast('החשבון אומת בהצלחה! ניתן להתחבר כעת.', 'success');
        document.getElementById('confirm-section').classList.add('hidden');
        document.getElementById('register-form').classList.remove('hidden');
        switchAuthTab('login');
        document.getElementById('login-email').value = pendingEmail;
    });
}