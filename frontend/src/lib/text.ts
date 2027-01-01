export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

// EC2 node names are long host names whose first label already identifies the node.
export const shortNode = (name: string) => (/^ip-[\d-]+\./.test(name) ? name.split('.')[0] : name)
