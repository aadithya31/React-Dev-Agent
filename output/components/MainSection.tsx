import { React } from 'react';
import { Hero } from './Hero';
import { About } from './About';
import { Contact } from './Contact';

export const MainSection: React.FC = () => {

  return (
    <main className="w-full py-8 px-4">
      <Hero />
      <About />
      <Contact />
    </main>
  );
};
