import {
  adultElephant, deer, distantNilgiriHills, elephantCalf, foregroundGrass, forestFloor, lowerDie, photographicPlate,
  projectionLines, registrationMarks, rightBamboo, tinyBirds, upperDie,
} from '../assets/manifest'

const PROCESSOR: ReadonlyArray<readonly [string, string]> = [
  ['lines', projectionLines], ['plate', photographicPlate], ['deer', deer],
  ['upper', upperDie], ['lower', lowerDie], ['marks', registrationMarks],
]
const CROSSING: ReadonlyArray<readonly [string, string]> = [
  ['hills', distantNilgiriHills], ['floor', forestFloor], ['adult', adultElephant], ['calf', elephantCalf],
  ['bamboo', rightBamboo], ['birds', tinyBirds], ['grass', foregroundGrass],
]

function Layers({ of }: { of: ReadonlyArray<readonly [string, string]> }) {
  return of.map(([name, src]) => (
    <div key={name} className={`mc-layer mc-layer--${name}`}>
      <div className="mc-layer__bleed"><img src={src} alt="" /></div>
    </div>
  ))
}

export const ProcessorArt = () => (
  <div className="mc-processor" aria-hidden="true"><div className="mc-processor__inner"><Layers of={PROCESSOR} /></div></div>
)
export const CrossingArt = () => <div className="mc-crossing" aria-hidden="true"><Layers of={CROSSING} /></div>
