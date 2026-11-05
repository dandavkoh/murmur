import i18n from "./i18n";

/** Speaker label (`A`) → name given by the user; a missing or blank name means "not named yet". */
export type SpeakerNames = Readonly<Record<string, string | null | undefined>>;

export function namesOf(speakers: readonly { label: string; name: string | null }[]): SpeakerNames {
  return Object.fromEntries(speakers.map((s) => [s.label, s.name]));
}

/** The name if there is one, else "Speaker A". Every place that shows a speaker goes through here. */
export function speakerName(label: string, names: SpeakerNames): string {
  return names[label]?.trim() || i18n.t("speakers.unnamed", { label });
}

// `@A` as the backend writes it into summaries; a leading word character (an e-mail) is not a reference.
const REF = /(?<!\w)@([A-Za-z0-9]{1,10})\b/g;

/** Replaces `@A` with the speaker's name; labels that are not speakers of the meeting stay as they are. */
export function replaceSpeakerRefs(text: string, names: SpeakerNames): string {
  return text.replace(REF, (whole, label: string) =>
    label in names ? speakerName(label, names) : whole,
  );
}
