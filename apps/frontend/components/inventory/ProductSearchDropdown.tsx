'use client';

import React, { useState } from 'react';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Command, CommandInput, CommandList, CommandEmpty, CommandGroup, CommandItem } from '@/components/ui/command';
import { Button } from '@/components/ui/button';
import { Search, Loader2 } from 'lucide-react';
import { useProductSearch } from '@/hooks/useProductSearch';
import { ProductSearchResult } from '@/types';
import { cn } from '@/lib/utils';

interface ProductSearchDropdownProps {
    onSelect: (product: ProductSearchResult) => void;
    context?: 'purchase' | 'billing' | 'procurement';
    placeholder?: string;
    className?: string;
    /** open the list as soon as the field appears (for a popup whose first job is to pick a product) */
    defaultOpen?: boolean;
}

export function ProductSearchDropdown({ onSelect, context = 'purchase', placeholder = "Search products...", className = "", defaultOpen = false }: ProductSearchDropdownProps) {
    const [open, setOpen] = useState(defaultOpen);
    const [query, setQuery] = useState('');
    const [activeValue, setActiveValue] = useState('');
    
    const { data: searchResults = [], isFetching } = useProductSearch(query, context);

    const handleSelect = (product: ProductSearchResult) => {
        onSelect(product);
        setOpen(false);
        setQuery('');
    };

    const showList = isFetching || searchResults.length > 0 || query.trim().length >= 2;

    const resultsMarkup = (
        <CommandList className="max-h-64 overflow-y-auto">
            {isFetching && searchResults.length === 0 ? (
                <div className="flex items-center justify-center p-4 text-sm text-muted-foreground">
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Searching...
                </div>
            ) : (
                <>
                    {query.trim().length >= 2 && searchResults.length === 0 && !isFetching && (
                        <CommandEmpty>No products found.</CommandEmpty>
                    )}
                    {searchResults.length > 0 && (
                        <CommandGroup>
                            {searchResults.map((product: ProductSearchResult, idx: number) => (
                                <CommandItem
                                    key={`${product.id}-${idx}`}
                                    value={`${product.id}-${idx}`}
                                    onSelect={() => handleSelect(product)}
                                    className="flex flex-col items-start px-4 py-2.5 min-h-[44px] cursor-pointer"
                                >
                                    <div className="font-medium text-slate-800">{product.name}</div>
                                    <div className="text-xs text-slate-500 flex justify-between w-full mt-0.5 gap-3">
                                        <span className="truncate">{product.manufacturer}</span>
                                        <span className="shrink-0">Pack: {product.packSize || 1} {product.packType || ''}</span>
                                    </div>
                                </CommandItem>
                            ))}
                        </CommandGroup>
                    )}
                </>
            )}
        </CommandList>
    );

    // Single inline search box when defaultOpen (e.g. inside AddToShortbook modal) — avoids duplicate trigger + popover inputs
    if (defaultOpen) {
        return (
            <div className="relative">
                <Command shouldFilter={false} value={activeValue} onValueChange={setActiveValue}
                    className={cn("overflow-visible rounded-md border border-input bg-background", className)}>
                    <CommandInput
                        autoFocus
                        placeholder={placeholder}
                        value={query}
                        onValueChange={setQuery}
                        className="h-10"
                    />
                    {showList && (
                        <div className="absolute left-0 right-0 top-full z-[120] mt-1 rounded-md border bg-popover shadow-lg">
                            {resultsMarkup}
                        </div>
                    )}
                </Command>
            </div>
        );
    }

    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger asChild>
                <Button
                    variant="outline"
                    role="combobox"
                    aria-expanded={open}
                    className={cn("w-full justify-start text-muted-foreground font-normal bg-white rounded-md border border-gray-300 shadow-sm focus:border-primary focus:ring-1 focus:ring-primary hover:bg-gray-50 transition-colors", className)}
                >
                    <Search className="mr-2 h-4 w-4 shrink-0 text-gray-400" />
                    {placeholder}
                </Button>
            </PopoverTrigger>
            <PopoverContent className="w-[var(--radix-popover-trigger-width)] min-w-[280px] p-0" align="start">
                <Command 
                    shouldFilter={false} 
                    value={activeValue} 
                    onValueChange={setActiveValue}
                >
                    <CommandInput 
                        placeholder={placeholder} 
                        value={query} 
                        onValueChange={setQuery} 
                    />
                    {resultsMarkup}
                </Command>
            </PopoverContent>
        </Popover>
    );
}
