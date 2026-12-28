# Draft clause: LGPL libraries in a commercial MAST licence

DRAFT. Not legal advice. For Cliff and a lawyer to review and change.

## Why

MAST ships libraries under the LGPL: paramiko (LGPL-2.1), psycopg and psycopg-binary (LGPL-3.0-only), and in the Linux installers libkeyutils and libcrypt (LGPL-2.1-or-later). When MAST is combined with an LGPL library and given to a user, the LGPL sets a condition on the terms of the combined work:

- LGPL-2.1 section 6: the terms must "permit modification of the work for the customer's own use and reverse engineering for debugging such modifications".
- LGPL-3.0 section 4: the terms must "taken together, effectively do not restrict modification of the portions of the Library contained in the Combined Work and reverse engineering for debugging such modifications".

The BSL 1.1 text in `LICENSE` has no reverse-engineering clause, and no clause on third-party components. A commercial licence is a separate text. If it has no clause like the one below, it may fail the condition above. Check each commercial licence text against it.

## Draft clause

> **Third-party components.** The Software includes components that their owners license under the GNU Lesser General Public License ("LGPL components"). They are listed in the file THIRD_PARTY_NOTICES.md of the Software. This agreement does not change the licence that applies to an LGPL component, and it does not restrict the rights that the LGPL gives you. In particular, and whatever else this agreement says, you may modify an LGPL component for your own use, you may combine the Software with your modified version, and you may reverse engineer the Software to the extent needed to debug such modifications. Any term of this agreement that prohibits reverse engineering or modification does not apply to those acts.

## Notes for the lawyer

- The clause is a floor. It leaves the rest of a no-reverse-engineering term in place.
- The phrase "to the extent needed to debug such modifications" follows the LGPL text. Wider words would give more than the LGPL needs.
- The clause says nothing about the Business Source License. The BSL covers MAST only, and the LGPL rights hold under it as they are.
