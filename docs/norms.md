# Norm register

Dossra keeps a register of norms: number, edition, title, publisher, status, the date it applies from, the edition
that replaced it, topics, keywords, section numbers with the office's own notes, and a link to the publisher's viewer.

## The SIA rule

Until SIA gives written permission, Dossra stores no text from SIA norms. Not in the register, not in the index, not
in notes, and no reconstructed or paraphrased passages. Section entries hold only the section number, a short title
and the office's own words. The same care applies to VKF and other publishers.

People open the norm itself through the publisher's viewer or the office's licensed copy.

## Change alerts

- When an edition is marked "ersetzt" or "zurückgezogen", every active project linked to it gets an alert
  (`norms.check_replacements`, daily, and at once when an admin registers a new edition).
- Watched public pages (VKF, SIA news, cantonal law) are fetched weekly; a changed page raises an alert
  (`norms.check_watches`). Off when `DOSSRA_OUTBOUND_ENABLED=false`.

## Import

`dossra seed-norms file.csv` or the admin screen. Columns: `code, edition, title, publisher, status, viewer_url,
topics, keywords` (lists separated by `;`). Status `ungeprüft` imports as "gültig" and not verified.
