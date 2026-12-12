/** Choices shared by the request form and the delivery detail panels. Values match the API. */

export const COST_PAYERS: [string, string][] = [
  ["NOT_AGREED", "Not yet agreed"],
  ["FARMER", "Farmer"],
  ["BUYER", "Buyer"],
  ["SHARED", "Shared between farmer and buyer"],
  ["OTHER", "Other party (explain in notes)"],
];

export const CONSENT_METHODS: [string, string][] = [
  ["IN_PERSON_VERBAL", "Verbal, in person with me"],
  ["IN_PERSON_SIGNED", "Signed or thumb-printed paper form"],
  ["PHONE_CALL", "Phone call with me"],
];

export const CONSENT_SCOPES: [string, string][] = [
  ["CREATE_REQUEST", "Arrange collection and delivery of this produce"],
  ["SHARE_CONTACT", "Share their phone number with the driver and buyer"],
  ["CONFIRM_HANDOVER", "Let me confirm handover of the produce to the driver"],
];

export const LANGUAGES: [string, string][] = [
  ["en", "English"], ["bem", "Bemba"], ["nya", "Nyanja"], ["ton", "Tonga"], ["loz", "Lozi"],
  ["kao", "Kaonde"], ["lun", "Lunda"], ["lue", "Luvale"],
];

export const DEFAULT_STATEMENT =
  "Ulimi Connect will arrange a driver to collect your produce and take it to the buyer. " +
  "Your name, village and the produce will be shared with the driver. Payment for the produce " +
  "and for transport is agreed between you and the buyer, not by Ulimi Connect. You can withdraw at any time by calling your extension office.";
