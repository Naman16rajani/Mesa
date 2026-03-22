import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import Landing from './Landing'
import Wizard from '../components/Wizard'
import VoiceTest from './VoiceTest'
import { useMesaStore } from '../store/useMesaStore'

export default function Home() {
  const { runId } = useMesaStore()
  const [launched, setLaunched] = useState(false)
  const [searchParams] = useSearchParams()
  const isVoiceTest = searchParams.has('voice-test')

  let page
  if (isVoiceTest) {
    page = <VoiceTest />
  } else if (launched || runId) {
    page = (
      <div className="bg-cream text-ink min-h-screen">
        <Wizard />
      </div>
    )
  } else {
    page = (
      <div className="bg-cream text-ink min-h-screen">
        <Landing onLaunch={() => setLaunched(true)} />
      </div>
    )
  }

  return <>{page}</>
}
