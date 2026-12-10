import { Sidebar } from './components/Sidebar';
import { StarfieldCanvas } from './components/StarfieldCanvas';
import { ActivityHistoryScreen } from './screens/ActivityHistoryScreen';
import { AiChatScreen } from './screens/AiChatScreen';
import { BootScreen } from './screens/BootScreen';
import { CommandCenterScreen } from './screens/CommandCenterScreen';
import { DeveloperStudioScreen } from './screens/DeveloperStudioScreen';
import { FileIntelligenceScreen } from './screens/FileIntelligenceScreen';
import { KnowledgeMemoryScreen } from './screens/KnowledgeMemoryScreen';
import { ScreenVisionScreen } from './screens/ScreenVisionScreen';
import { SecurityCenterScreen } from './screens/SecurityCenterScreen';
import { SettingsScreen } from './screens/SettingsScreen';
import { ToolsConnectorsScreen } from './screens/ToolsConnectorsScreen';
import { VoiceAssistantScreen } from './screens/VoiceAssistantScreen';
import { WorkflowsScreen } from './screens/WorkflowsScreen';
import { UltronProvider, useUltron } from './store/ultronStore';

function UltronShell() {
  const { screen } = useUltron();

  if (screen === 'boot') {
    return (
      <div className="min-h-screen bg-dark-surface relative">
        <StarfieldCanvas />
        <BootScreen />
      </div>
    );
  }

  return (
    <div className="min-h-screen flex bg-dark-surface relative">
      <StarfieldCanvas />
      <Sidebar />
      {screen === 'command-center' && <CommandCenterScreen />}
      {screen === 'ai-chat' && <AiChatScreen />}
      {screen === 'voice-assistant' && <VoiceAssistantScreen />}
      {screen === 'developer-studio' && <DeveloperStudioScreen />}
      {screen === 'workflows' && <WorkflowsScreen />}
      {screen === 'tools-connectors' && <ToolsConnectorsScreen />}
      {screen === 'knowledge-memory' && <KnowledgeMemoryScreen />}
      {screen === 'file-intelligence' && <FileIntelligenceScreen />}
      {screen === 'screen-vision' && <ScreenVisionScreen />}
      {screen === 'activity-history' && <ActivityHistoryScreen />}
      {screen === 'security-center' && <SecurityCenterScreen />}
      {screen === 'settings' && <SettingsScreen />}
    </div>
  );
}

export default function App() {
  return (
    <UltronProvider>
      <UltronShell />
    </UltronProvider>
  );
}
