import { describe, expect, it } from 'vitest'
import {
  citationsOutsideAnswer,
  momentChipFromLink,
  placedMoments,
  stripMomentChips,
} from './recording-moment-chip'

const origin = 'https://quri.example'
const chip = (label: string, t: string) =>
  ' [' + label + '](/courses/sample/lectures/lecture-01/recording?t=' + t + '#quri-moment)'

describe('recording moment chips', () => {
  it('recognises only links the server placed inside an answer', () => {
    const placed = momentChipFromLink(
      '/courses/sample/lectures/lecture-01/recording?t=129.00#quri-moment',
      origin
    )
    expect(placed?.seconds).toBe(129)
    expect(placed?.recordingPath).toBe('/courses/sample/lectures/lecture-01/recording')
    expect(
      momentChipFromLink('/courses/sample/lectures/lecture-01/recording?t=129.00', origin)
    ).toBeNull()
    expect(momentChipFromLink('https://example.org/recording?t=1#quri-moment', origin)).toBeNull()
  })

  it('lists placed moments and removes the links when copying', () => {
    const content =
      'First sentence.' + chip('2:09', '129.00') + ' Second.' + chip('1:39:27', '5967.84')
    expect([...placedMoments(content)]).toEqual([
      '/courses/sample/lectures/lecture-01/recording|129.00',
      '/courses/sample/lectures/lecture-01/recording|5967.84',
    ])
    expect(stripMomentChips(content)).toBe('First sentence. Second.')
  })

  it('hides inline recording moments from the citation list but keeps the rest', () => {
    const content = 'EDA is exploratory analysis.' + chip('2:09', '129.00')
    const citations = [
      {
        title: 'Unit 1-4, 2:09',
        documentType: 'link',
        externalUrl: origin + '/courses/sample/lectures/lecture-01/recording?t=129.00',
      },
      {
        title: 'Unit 1-4, 4:40',
        documentType: 'link',
        externalUrl: origin + '/courses/sample/lectures/lecture-01/recording?t=280.00',
      },
      { title: 'Handout', documentType: 'file', externalUrl: null },
    ]
    expect(citationsOutsideAnswer(content, citations, origin).map((c) => c.title)).toEqual([
      'Unit 1-4, 4:40',
      'Handout',
    ])
    expect(citationsOutsideAnswer('No chips here.', citations, origin)).toHaveLength(3)
  })

  it('parses, strips, and deduplicates range moment chips (?t=&end=)', () => {
    const placed = momentChipFromLink(
      '/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00#quri-moment',
      origin
    )
    expect(placed).toEqual({
      label: '',
      path: '/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00',
      recordingPath: '/courses/sample/lectures/lecture-01/recording',
      seconds: 760,
      endSeconds: 805,
    })

    const content =
      'Topic explained.' +
      ' [12:40\u201313:25](/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00#quri-moment)' +
      ' More text.'
    expect([...placedMoments(content)]).toEqual([
      '/courses/sample/lectures/lecture-01/recording|760.00|805.00',
    ])
    expect(stripMomentChips(content)).toBe('Topic explained. More text.')

    const citations = [
      {
        title: 'Unit 1-4, 12:40\u201313:25',
        documentType: 'link',
        externalUrl:
          origin + '/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00',
      },
      { title: 'Handout', documentType: 'file', externalUrl: null },
    ]
    expect(citationsOutsideAnswer(content, citations, origin).map((c) => c.title)).toEqual([
      'Handout',
    ])
  })
})
