import { React } from 'react';
import { MainHeader } from './MainHeader';
import { MainSection } from './MainSection';
import { MainFooter } from './MainFooter';

export const App: React.FC = () => {

  return (
    <div className="min-h-screen">
      <MainHeader />
      <MainSection />
      <MainFooter />
    </div>
  );
};
