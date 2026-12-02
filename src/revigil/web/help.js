// Help tab: step-by-step guides with screenshots (made from the demo data, see revigil/demo.py) and official links.
const LINKS = {
  appPasswords: "https://myaccount.google.com/apppasswords",
  googleHelp: "https://support.google.com/accounts/answer/185833",
  twoStep: "https://myaccount.google.com/signinoptions/twosv",
  gmailImap: "https://support.google.com/mail/answer/7126229",
  msForward: "https://support.microsoft.com/office/turn-on-automatic-forwarding-in-outlook-7f2670a1-7fff-4475-8a3c-5822d63b0c8e",
  msAppPw: "https://support.microsoft.com/account-billing/how-to-get-and-use-app-passwords-5896ed9b-4263-e681-128a-a6f2979a7944",
  msBasic: "https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/deprecation-of-basic-authentication-exchange-online",
  wosProfile: "https://www.webofscience.com/wos/author/my-profile",
  wosHelp: "https://webofscience.help.clarivate.com/en-us/Content/peer-review-in-wos-researcher-profile.html",
  wosRecognition: "https://clarivate.com/academia-government/scientific-and-academic-research/publisher-solutions/web-of-science-reviewer-recognition-service/get-recognition-for-your-peer-reviews/",
};
const ext = (key, text) => `<a href="${LINKS[key]}" target="_blank" rel="noopener">${text} ↗</a>`;
const shot = (file, caption) => `<figure class="shot"><img src="/static/help/${file}" alt="${caption}" loading="lazy"><figcaption>${caption}</figcaption></figure>`;

const HELP = [
  ["start", "1. Start Revigil", `
    <p>Revigil runs in the background. Open it from the <b>Start menu → Revigil</b>, or click the green <b>R</b> icon in the
    taskbar tray (bottom right; it may be under the <b>^</b> arrow). It starts by itself when Windows starts.</p>
    <p>Closing the window does not stop Revigil; it keeps checking your mail. To stop it, right-click the tray icon → <b>Quit</b>.</p>
    ${shot("overview.png", "The Overview: reviews done, points per section, recommendations, what is due.")}`],
  ["gmail", "2. Add a Gmail mailbox (app password)", `
    <p>Google does not let other programs log in with your normal Google password. You make a separate
    16-letter <b>app password</b> for Revigil. It only works for mail, and you can delete it any time.</p>
    <ol>
      <li>Turn on <b>2-Step Verification</b> if it is not on yet: ${ext("twoStep", "myaccount.google.com/signinoptions/twosv")}.</li>
      <li>Open ${ext("appPasswords", "myaccount.google.com/apppasswords")}, signed in to the <b>same</b> Gmail account you will add.</li>
      <li>Type the name <b>Revigil</b> and click <b>Create</b>. Google shows a password like <code>abcd efgh ijkl mnop</code>.
        Copy it (the spaces do not matter).</li>
      <li>In Revigil go to <a href="#settings">Settings</a> → <b>Add or update a mailbox</b>. Type your Gmail address; the server
        names fill in by themselves. Paste the app password and click <b>Check access and save</b>.</li>
      <li>Revigil logs in (reading and sending, nothing is sent) and saves the mailbox only when that works.
        The <b>Access</b> column then says <span class="pill good">verified</span>.</li>
    </ol>
    ${shot("settings.png", "Settings: the saved mailbox shows \"verified\"; below it, the form to add another.")}
    <p class="small">Google's own guide, with pictures: ${ext("googleHelp", "Sign in with app passwords")}.
    If the page says app passwords are not available, your account is a work or school account whose administrator turned them off.</p>`],
  ["m365", "3. Work mailboxes (Microsoft 365 / Outlook)", `
    <p>When you type an address whose mail is run by Microsoft 365 (many universities and institutes), Revigil shows a note.
    Microsoft has switched off password logins for most organisations
    (${ext("msBasic", "Microsoft's announcement")}), so the check may fail even with the right password.</p>
    ${shot("popup365.png", "The note Revigil shows for a Microsoft 365 address.")}
    <ol>
      <li><b>Try it first.</b> Some organisations still allow it, sometimes with an app password
        (${ext("msAppPw", "Microsoft: app passwords")}).</li>
      <li><b>Forward review e-mails to Gmail.</b> In Outlook, make a rule that forwards mail from the journal systems to a Gmail
        account that Revigil watches (${ext("msForward", "Microsoft: automatic forwarding")}).</li>
      <li><b>Ask IT</b> to allow IMAP for your account.</li>
    </ol>`],
  ["access", "4. What the Access column means", `
    <table class="small"><tr><td><span class="pill good">verified</span></td><td>Reading and sending both work. Everything is on.</td></tr>
    <tr><td><span class="pill warn">read only</span></td><td>Revigil can see review e-mails but cannot send, so it cannot forward to Web of Science
      or send alert copies from this mailbox.</td></tr>
    <tr><td><span class="pill bad">failed</span></td><td>The last check failed; the reason is shown under it. Make a new app password and save the mailbox again.</td></tr>
    <tr><td><span class="pill bad">no password</span></td><td>Type the password again and click <b>Check access and save</b>.</td></tr></table>
    <p class="small">Passwords are kept in Windows Credential Manager (service "Revigil"), never in a file. Click <b>Test</b> any time to check again.</p>`],
  ["wos", "5. Get credit on Web of Science", `
    <p>The <a href="#mail">Mail &amp; Web of Science</a> tab has <b>one row per manuscript</b>, built from its e-mails: the invitation,
    the 1st, 2nd and 3rd reminders, the date each round's review was sent, and the editor's decisions.
    E-mails are matched by manuscript ID or by title, so a "thank you" that names only the title still lands on the right row.</p>
    ${shot("mail.png", "Mail & Web of Science: one manuscript ready to send, and one row per manuscript.")}
    <p><b>When a review goes to Web of Science.</b> Not after every round: a manuscript is <span class="pill warn">ready to send</span>
    only when the editor's <b>final decision</b> (accept or reject) has arrived. Until then it shows <span class="pill">after final decision</span>.
    Then click <b>Send to WoS</b>: the journal's last "thank you for your review" e-mail is forwarded, unchanged, to
    <code>reviews@webofscience.com</code> (if that e-mail is too old to be found, the decision e-mail is sent instead).
    In Settings you can make this automatic. Need it earlier? <b>send now</b> forwards it straight away.</p>
    <ol>
      <li>The forward is sent from the mailbox chosen in Settings. That address must be listed on your Web of Science profile
        (${ext("wosProfile", "My profile")} → Settings → e-mail addresses), or Web of Science cannot match the review to you.</li>
      <li>Revigil sees the forward in your Sent folder (and Web of Science's reply) and marks the row <span class="pill good">sent</span>; once Web of Science replies "Processing review" it shows <span class="pill good">added to WoS</span>.</li>
      <li>An e-mail in the wrong row? Open "<i>n</i> e-mails" under the title and click × to remove it.</li>
    </ol>
    <p class="small">Clarivate's guides: ${ext("wosHelp", "Managing peer reviews")} · ${ext("wosRecognition", "Get recognition for your peer reviews")}.</p>`],
  ["articles", "6. Articles, rounds and checks", `
    <p>The <a href="#articles">Articles</a> tab lists every manuscript. Open one to see each round: how many points the review
    made, how many earlier comments the authors followed, the recommendation, and whether it was sent to Web of Science.</p>
    ${shot("article.png", "One article: rounds, improvement between rounds, and the three checks.")}
    <ul>
      <li><b>Data integrity</b>: recomputes P values, confidence intervals, percentages, GRIM, last-digit test, and looks for reused images.</li>
      <li><b>References</b>: looks every reference up in Crossref; flags wrong details, retractions and expressions of concern,
        and shows the sentence where each one is cited.</li>
      <li><b>Authors</b>: looks the authors up in OpenAlex: output, retractions, self-citation, and whether you have published with them.</li>
    </ul>
    <p class="small">A flag is a reason to look, not proof of a problem. Check each one by hand before it goes in a review.</p>`],
  ["trouble", "7. If something goes wrong", `
    <table class="small">
    <tr><td><b>"forbidden"</b></td><td>Revigil was restarted while the window was open. Press <b>F5</b>.</td></tr>
    <tr><td><b>"Google rejected this address/password pair"</b></td><td>Use an app password, not your Google password; make sure it was made in the same account;
      make a new one if you changed your Google password.</td></tr>
    <tr><td><b>"could not reach ..."</b></td><td>The server name is wrong, or the network blocks it. Check the IMAP/SMTP host and port.</td></tr>
    <tr><td><b>No tray icon</b></td><td>Start menu → Revigil starts it again.</td></tr>
    <tr><td><b>Anything else</b></td><td>The log is in <code>%LOCALAPPDATA%\\Revigil\\revigil.log</code> on Windows (<code>revigil.log</code> in Revigil's data folder elsewhere); it never contains passwords or manuscript text.</td></tr>
    </table>`],
];

function renderHelp(section) {
  const el = document.getElementById("help");
  el.innerHTML = `<h2>How to use Revigil</h2>
  <div class="help-layout"><nav class="help-toc">${HELP.map(([id, t]) => `<a href="#help/${id}">${t}</a>`).join("")}</nav>
  <div>${HELP.map(([id, t, body]) => `<div class="card" id="help-${id}"><h3>${t}</h3>${body}</div>`).join("")}
  <p class="small muted">The screenshots use made-up demo data.</p></div></div>`;
  if (section) { const s = document.getElementById(`help-${section}`); if (s) s.scrollIntoView(); }
  else window.scrollTo(0, 0);
}
