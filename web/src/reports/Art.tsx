import {
  crossingAdult, crossingBamboo, crossingBirds, crossingCalf, crossingFloor, crossingGrass, crossingHills,
  packageBottom, packageBox, packageGuides, packageLower, packageMarks, packageTop, packageUpper,
} from '../assets/manifest'

type Layers = ReadonlyArray<readonly [string, string]>
const CROSSING: Layers = [
  ['hills', crossingHills], ['floor', crossingFloor], ['adult', crossingAdult], ['calf', crossingCalf],
  ['bamboo', crossingBamboo], ['birds', crossingBirds], ['grass', crossingGrass],
]
const PACKAGE: Layers = [
  ['box', packageBox], ['guides', packageGuides], ['bottom', packageBottom], ['lower', packageLower],
  ['upper', packageUpper], ['top', packageTop], ['marks', packageMarks],
]

function Art({ name, layers, className = '' }: { name: string; layers: Layers; className?: string }) {
  return (
    <div className={`reports-art reports-art--${name} ${className}`} aria-hidden="true">
      <div className="reports-art__stage">
        {layers.map(([layer, src]) => (
          <div key={layer} className={`reports-art__layer reports-art__layer--${layer}`}>
            <div className="reports-art__bleed"><img src={src} alt="" /></div>
          </div>
        ))}
      </div>
    </div>
  )
}

/** Figma "Wildlife / Nilgiri crossing"; `large` is the same drawing at 450 by 150. */
export const Crossing = ({ large = false }: { large?: boolean }) =>
  <Art name="crossing" layers={CROSSING} className={large ? 'reports-art--large' : ''} />
/** Figma "Field drawing / Archive package". */
export const PackageDrawing = () => <Art name="package" layers={PACKAGE} />
