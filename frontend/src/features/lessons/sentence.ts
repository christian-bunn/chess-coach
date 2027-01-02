/** The first sentence of a text: what a phone's list has room for. The rest is said on opening what it's about. */
export const firstSentence = (text: string) => text.split('. ')[0].replace(/\.?$/, '.')
